"""Bounded authorized company research, independent of portfolio identity.

Retrieval dates are not financial-period dates. Cached evidence never qualifies
a recommendation or establishes fair value.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from math import isfinite
from zoneinfo import ZoneInfo
import json
import os
import re

from .p1_research import company_research
from .financial_trends import summarize as financial_trends, earnings_evidence
from .fundamental_quality import summarize as fundamental_quality
from .financial_strength import summarize as financial_strength, DETAIL_NAMES
from .earnings_quality import summarize as earnings_quality, INCOME_NAMES
from . import peer_research, shareholding_research, quarterly_financials
from .corporate_action_normalization import normalize_reported_actions, reported_crossings

ISIN = re.compile(r"^IN[A-Z0-9]{10}$")
HORIZONS = ("LONG_TERM", "SHORT_TERM", "SWING")
SECTIONS = ("profile","ratios","income_statement","balance_sheet","cash_flow","shareholding","corporate_actions","competitors","quarterly_income")
NORMALIZATION_VERSION=2
ANNUAL_HISTORY_CACHE_DAYS=7
ANNUAL_SECTIONS=("income_statement","balance_sheet","cash_flow")
MAX_PRIORITY_STREAK=3
FRESH_REPORT_HOURS=24
PARTIAL_REUSE_HOURS=18
GLOBAL_DIAGNOSTICS={"PROVIDER_ACCESS_REJECTED","PROVIDER_RATE_LIMITED","PROVIDER_RECOVERY_COOLDOWN","RECOVERY_STORAGE_UNAVAILABLE","UPSTOX_TOKEN_MISSING"}
REFRESH_OUTCOMES=("NO_CANDIDATES","PROVIDER_COOLDOWN","NO_DUE_CANDIDATES","CLAIM_NOT_ACQUIRED","AVAILABLE","PARTIAL","UNAVAILABLE")


def permitted():
    return (os.getenv("ATLAS_AUTOMATIC_COMPANY_RESEARCH_ENABLED","false").lower()=="true"
            and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true"
            and os.getenv("MARKET_DATA_ENTITLEMENT_CONFIRMED","false").lower()=="true"
            and bool(os.getenv("UPSTOX_ACCESS_TOKEN","").strip()))


def identify(snapshot):
    for section in snapshot["sections"]:
        if section["status"]!="READY" or section["section"] not in ("NSE","BSE"):
            continue
        for horizon in HORIZONS:
            for item in (section.get("result") or {}).get("horizons",{}).get(horizon,{}).get("candidates",[]):
                isin=item.get("isin")
                if isinstance(isin,str) and ISIN.fullmatch(isin) and item.get("exchange")==section["section"]:
                    yield item,isin


def identify_priority(snapshot,instant=None,*,fip_items=None):
    # Reuse the strict, current, cross-venue FIP shortlist, not a new score.
    if instant is not None:
        for item,isin in (identify_fip_priority(snapshot,instant) if fip_items is None else fip_items):
            yield item,isin
    yield from identify(snapshot)
    # The analyst's current non-FIP watches come from the separately ranked
    # multi-strategy shortlist. Give those exact public identities the same
    # source-acquisition opportunity as Elite/FIP watches. This only changes
    # queue order; it does not attach or qualify a financial observation.
    strategy=snapshot.get("multi_strategy")
    if (snapshot.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY"
            and isinstance(strategy,dict) and strategy.get("methodology")=="MULTI-STRATEGY-1"
            and strategy.get("status")=="RESEARCH_AVAILABLE" and strategy.get("qualified") is False
            and isinstance(strategy.get("items"),list) and len(strategy["items"])<=10):
        current={}
        for section in snapshot.get("sections",[]):
            if not isinstance(section,dict) or section.get("status")!="READY" or section.get("section") not in ("NSE","BSE"):
                continue
            result=section.get("result") or {}
            coverage=result.get("discovery_coverage") or {}
            if (coverage.get("calendar_status")!="PUBLISHED_SESSION"
                    or coverage.get("calendar_checked_on")!=snapshot.get("research_date")
                    or not isinstance(coverage.get("expected_session"),str)):
                continue
            rows=result.get("company_research_universe")
            if not isinstance(rows,list) or len(rows)>20000:continue
            current[section["section"]]={
                (r.get("id"),r.get("isin"),r.get("as_of")) for r in rows
                if isinstance(r,dict) and r.get("exchange")==section["section"]
                and type(r.get("id")) is int and isinstance(r.get("isin"),str)
                and ISIN.fullmatch(r["isin"])
            },coverage["expected_session"]
        for item in strategy["items"]:
            if not isinstance(item,dict) or item.get("qualified") is not False:continue
            venue=item.get("exchange");selected=current.get(venue)
            if (selected and item.get("as_of")==selected[1]
                    and (item.get("id"),item.get("isin"),item.get("as_of")) in selected[0]):
                yield item,item["isin"]
    # Deepen the actual Elite candidates without expanding report attachment.
    for section in snapshot.get("sections",[]):
        if section.get("status")!="READY" or section.get("section") not in ("NSE","BSE"):
            continue
        result=section.get("result") or {}
        coverage=result.get("discovery_coverage") or {}
        expected=coverage.get("expected_session")
        if coverage.get("calendar_status")=="PUBLISHED_SESSION" and expected:
            for item in result.get("steady_momentum_candidates",[]):
                isin=item.get("isin")
                if isinstance(isin,str) and ISIN.fullmatch(isin) and item.get("exchange")==section["section"] and item.get("as_of")==expected and item.get("security_state") not in ("PCA","SME","RELIST","IPO","SUSPENDED_REPORTED"):
                    yield item,isin


def identify_fip_priority(snapshot,instant):
    from . import fip_research
    try:
        today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
        refs=set()
        for section in snapshot.get("sections",[]):
            venue=section.get("section")
            if venue not in ("NSE","BSE") or section.get("status")!="READY":continue
            result=section.get("result") or {};coverage=result.get("discovery_coverage") or {}
            if coverage.get("calendar_checked_on")!=today or coverage.get("calendar_status")!="PUBLISHED_SESSION":continue
            for row in result.get("steady_momentum_candidates",[]):
                if (row.get("exchange")==venue and row.get("as_of")==coverage.get("expected_session")
                    and row.get("adjustment_status")=="ADJUSTED" and type(row.get("id")) is int
                    and row.get("security_state") not in ("PCA","SME","RELIST","IPO","SUSPENDED_REPORTED")):
                    refs.add((venue,row["id"],row.get("isin"),row["as_of"]))
        # Apply the intersection BEFORE FIP's top-ten and representative
        # selection. Fill remaining slots with price-only research as before.
        seen=set()
        results=[fip_research.rank(snapshot,instant,required_refs=refs)] if refs else []
        if not results or len([i for i in results[0].get("items",[]) if not i.get("review_findings")])<10:
            results.append(fip_research.rank(snapshot,instant))
        for result in results:
            if result.get("status")!="PRICE_MATCHES_AVAILABLE":continue
            for item in result.get("items",[])[:10]:
                isin=item.get("isin")
                if (isinstance(isin,str) and re.fullmatch(r"INE[A-Z0-9]{9}",isin)
                        and item.get("exchange") in ("NSE","BSE")
                        and not item.get("review_findings") and isin not in seen):
                    seen.add(isin)
                    yield item,isin
                    if len(seen)>=10:return
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return


def identify_sample(snapshot,instant):
    """Only validated completed public histories from the bounded discovery sample."""
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    for section in snapshot.get("sections",[]):
        exchange=section.get("section")
        if exchange not in ("NSE","BSE") or section.get("status")!="READY":
            continue
        result=section.get("result") or {}
        rows=result.get("company_research_universe")
        if not isinstance(rows,list) or len(rows)>20000:
            continue
        count=result.get("eligible_count")
        if type(count) is not int or not len(rows)<=count<=20000:
            continue
        ids=[r.get("id") for r in rows if isinstance(r,dict)]
        if any(type(i) is not int or i<=0 for i in ids) or len(ids)!=len(rows) or len(set(ids))!=len(ids):
            continue
        for row in rows:
            isin=row.get("isin")
            if not isinstance(isin,str) or not re.fullmatch(r"INE[A-Z0-9]{9}",isin) or row.get("exchange")!=exchange:
                continue
            try:
                observed=datetime.strptime(row.get("as_of",""),"%Y-%m-%d").date()
            except (ValueError,TypeError):
                continue
            if 1<=(today-observed).days<=4:
                yield exchange,isin


def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS automatic_company_evidence(
        isin TEXT PRIMARY KEY, attempted_at TEXT NOT NULL, next_attempt_at TEXT NOT NULL,
        status TEXT NOT NULL, payload TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS automatic_company_annual_archive(
        isin TEXT PRIMARY KEY, retrieved_at TEXT NOT NULL, payload TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS automatic_company_action_archive(
        isin TEXT NOT NULL,event_date TEXT NOT NULL,action_type TEXT NOT NULL,
        observed_at TEXT NOT NULL,PRIMARY KEY(isin,event_date,action_type))""")
    db.execute("""CREATE TABLE IF NOT EXISTS automatic_company_rotation(
        scope TEXT PRIMARY KEY, priority_streak INTEGER NOT NULL)""")


def annual_capture(report,isin,instant):
    """Retain coherent exact-source annual evidence at its own original vintage.

    The overall report can now contain reused nonannual sections, so the oldest
    report timestamp is not necessarily the annual statement capture timestamp.
    Never combine different annual vintages or advance their dates.
    """
    try:
        if not re.fullmatch(r"INE[A-Z0-9]{9}",isin) or report.get("isin")!=isin:
            return None
        from .financial_strength import _block
        sections={};stamps=set()
        for key in ANNUAL_SECTIONS:
            data,source=_block(report,key)
            if not data or not source or not data.get("rows"):continue
            stamp=datetime.fromisoformat(source["retrieved_at"])
            if stamp.tzinfo is None or not instant-timedelta(days=ANNUAL_HISTORY_CACHE_DAYS)<=stamp<=instant:return None
            stamps.add(stamp)
            sections[key]=report["sections"][key]
        if not sections or len(stamps)!=1:
            return None
        stamp=next(iter(stamps))
        # Reject a capture that could not have existed at the latest report attempt.
        latest=datetime.fromisoformat(report.get("last_refresh_at") or report["retrieved_at"])
        if latest.tzinfo is None or not stamp<=latest<=instant:return None
        return {"isin":isin,"retrieved_at":stamp.isoformat(),"sections":sections,
                "available_sections":len(sections),"historical_cache_only":True,
                "notice":"Retained exact-source annual capture only. Not fresh company evidence or a forward estimate."}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return None


def _archive_actions(db,report,isin,instant):
    """Keep positive historical reports, never a certification of completeness."""
    try:
        source=report["sections"]["corporate_actions"]["source"]
        observed=datetime.fromisoformat(source["retrieved_at"])
        today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
        if observed.tzinfo is None or not instant-timedelta(days=1101)<=observed<=instant:return
        # Validate original exact provider/endpoint and event schema at its
        # original capture time. No freshness promotion of the company report.
        events=reported_crossings(report,isin,today-timedelta(days=1101),today,observed)
        for event in events:
            if event["date"]>observed.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat():continue
            db.execute("""INSERT INTO automatic_company_action_archive VALUES(?,?,?,?)
                ON CONFLICT(isin,event_date,action_type) DO UPDATE SET observed_at=excluded.observed_at
                WHERE automatic_company_action_archive.observed_at<excluded.observed_at""",
                (isin,event["date"],event["action_type"],observed.isoformat()))
    except (TypeError,ValueError,KeyError,AttributeError,OverflowError):return


def _archive(db,report,isin,instant):
    _archive_actions(db,report,isin,instant)
    from . import finsight_event_study
    finsight_event_study.retain(db,report,isin,instant)
    captured=annual_capture(report,isin,instant)
    if captured:
        db.execute("""INSERT INTO automatic_company_annual_archive VALUES(?,?,?)
            ON CONFLICT(isin) DO UPDATE SET retrieved_at=excluded.retrieved_at,payload=excluded.payload
            WHERE automatic_company_annual_archive.retrieved_at<=excluded.retrieved_at""",
            (isin,captured["retrieved_at"],json.dumps(captured,allow_nan=False)))


def text(value):
    return value.strip()[:180] if isinstance(value,str) else None


def number(value):
    if isinstance(value,bool) or value is None:
        return None
    try:
        n=float(str(value).strip().rstrip("%"))
        return n if isfinite(n) else None
    except (TypeError,ValueError,OverflowError):
        return None


def history(rows, category="category"):
    result=[]
    for row in rows[:40] if isinstance(rows,list) else []:
        if not isinstance(row,dict) or not text(row.get(category)):
            continue
        points=[]
        raw=row.get("history")
        for point in raw[:5] if isinstance(raw,list) else []:
            if not isinstance(point,dict):
                continue
            period=text(point.get("period"))
            value=number(point.get("value"))
            if period and value is not None:
                points.append({"period":period,"value":value})
        if points:
            result.append({"name":text(row[category]),"history":points})
    return result


def normalize(report, isin, instant):
    from .qsa_functional import DETAIL_FIELDS as QSA_DETAIL_FIELDS
    if report.get("isin")!=isin or not isinstance(report.get("sections"),dict):
        raise ValueError("COMPANY_IDENTITY_MISMATCH")
    sections={}
    for key in SECTIONS:
        section=report["sections"].get(key) or {}
        raw=section.get("data") if section.get("status")=="AVAILABLE" else None
        data=None
        if key=="profile" and isinstance(raw,dict):
            data={k:text(raw.get(k)) for k in ("sector","industry","company_name","company_profile") if text(raw.get(k))}
        elif key=="ratios" and isinstance(raw,list):
            data=[]
            for r in raw[:50]:
                if not isinstance(r,dict) or not text(r.get("name")):
                    continue
                company=number(r.get("company_value"))
                sector=number(r.get("sector_value"))
                if company is not None:
                    data.append({"name":text(r["name"]),"company_value":company,"sector_value":sector,
                                 "unit":r.get("unit") if r.get("unit") in ("PERCENT","RATIO") else "UNKNOWN",
                                 "sector_unit":r.get("sector_unit") if r.get("sector_unit") in ("PERCENT","RATIO") else "UNKNOWN"})
        elif key=="quarterly_income":
            data=quarterly_financials.normalize(raw,instant.astimezone(ZoneInfo("Asia/Kolkata")).date())
        elif key in ("income_statement","cash_flow") and isinstance(raw,dict):
            rows=history(raw.get(key))
            if rows:
                data={"units":text(raw.get("units_in")),"rows":rows,
                      "statement_type":text(raw.get("type")),"time_period":text(raw.get("time_period"))}
                if key=="cash_flow" and data["statement_type"]=="consolidated" and data["time_period"]=="yearly":
                    data["detail_rows"]=[r for r in history(raw.get("full_statement"),category="particular")
                                         if r["name"].strip().casefold() in (DETAIL_NAMES["cash_flow"]|QSA_DETAIL_FIELDS["cash_flow"])]
                if key=="income_statement" and data["statement_type"]=="consolidated" and data["time_period"]=="yearly":
                    # Full statement EPS lines have a different dimensional meaning
                    # from the aggregate monetary statement. Do not apply crore units.
                    detailed=history(raw.get("full_statement"),category="particular")
                    data["eps_rows"]=[r for r in detailed if r["name"].strip().casefold() in ("eps - basic","eps - diluted")]
                    data["detail_rows"]=[r for r in detailed if r["name"].strip().casefold() in (INCOME_NAMES|QSA_DETAIL_FIELDS["income_statement"])]
        elif key=="balance_sheet" and isinstance(raw,dict):
            rows=[]
            for point in raw.get("history",[])[:5] if isinstance(raw.get("history"),list) else []:
                if not isinstance(point,dict) or not text(point.get("period")):
                    continue
                values={k:number(point.get(k)) for k in ("total_asset","total_liability")}
                if any(v is not None for v in values.values()):
                    rows.append({"period":text(point["period"]),**values})
            if rows:
                data={"units":text(raw.get("units_in")),"rows":rows,
                      "statement_type":text(raw.get("type")),"time_period":text(raw.get("time_period"))}
                if data["statement_type"]=="consolidated" and data["time_period"]=="yearly":
                    data["detail_rows"]=[r for r in history(raw.get("full_statement"),category="particular")
                                         if r["name"].strip().casefold() in (DETAIL_NAMES["balance_sheet"]|QSA_DETAIL_FIELDS["balance_sheet"])]
        elif key=="shareholding":
            data=history(raw)
        elif key=="competitors" and isinstance(raw,list):
            data=[]
            for row in raw[:30]:
                if not isinstance(row,dict):
                    continue
                instrument=row.get("instrument_key")
                match=peer_research.KEY.fullmatch(instrument) if isinstance(instrument,str) else None
                name=text(row.get("name") or row.get("company_name"))
                if match and match.group(2)!=isin:
                    data.append({"name":name or match.group(2),"instrument_key":instrument,"sector":text(row.get("sector"))})
                elif name and not instrument:
                    data.append({"name":name,"sector":text(row.get("sector"))})
        elif key=="corporate_actions" and isinstance(raw,list):
            data=normalize_reported_actions(raw)
        source=section.get("source")
        endpoint=source.get("endpoint") if isinstance(source,dict) else None
        # Existing adapter supplies fixed public paths, never persist arbitrary URLs.
        if not isinstance(endpoint,str) or not re.fullmatch(r"/v2/fundamentals/[A-Z0-9%|._-]+/[a-z-]+",endpoint):
            endpoint=None
        sections[key]={"status":"AVAILABLE" if data else "UNAVAILABLE","data":data or None,
                       "source":{"provider":"UPSTOX","endpoint":endpoint,"retrieved_at":instant.isoformat()} if data else None}
        if (key=="corporate_actions" and section.get("status")=="REPORTED_EMPTY"
                and section.get("data")==[] and isinstance(source,dict)
                and source.get("provider")=="UPSTOX" and endpoint=="/v2/fundamentals/"+isin+"/corporate-actions"):
            sections[key]={"status":"REPORTED_EMPTY","data":[],
                "source":{"provider":"UPSTOX","endpoint":endpoint,"retrieved_at":instant.isoformat()},
                "diagnostic":"NO_EVENTS_REPORTED_NOT_VERIFIED_COMPLETE"}
            continue
        if not data:
            # Keep only fixed error labels; no raw HTTP messages or tokens.
            error=section.get("error")
            allowed={"NO_PROVIDER_RECORDS","PROVIDER_REQUEST_REJECTED","PROVIDER_HTTP_FAILURE",
                     "PROVIDER_ACCESS_REJECTED","PROVIDER_RATE_LIMITED","PROVIDER_RECOVERY_COOLDOWN",
                     "PROVIDER_RESPONSE_TOO_LARGE","PROVIDER_SCHEMA_INVALID","UPSTOX_SCHEMA_MISMATCH",
                     "PROVIDER_REQUEST_FAILED","RECOVERY_STORAGE_UNAVAILABLE","UPSTOX_TOKEN_MISSING",
                     "UPSTOX_RATIO_SCHEMA_INVALID"}
            sections[key]["diagnostic"]=error if isinstance(error,str) and error in allowed else (
                "UNSUPPORTED_OR_EMPTY_NORMALIZED_DATA" if section.get("status")=="AVAILABLE" else "UNAVAILABLE_REASON_UNKNOWN")
            if key=="competitors" and endpoint in (f"/v2/fundamentals/{isin}/competitors",
                f"/v2/fundamentals/NSE_EQ%7C{isin}/competitors",f"/v2/fundamentals/BSE_EQ%7C{isin}/competitors"):
                sections[key]["attempted_endpoint"]=endpoint
    available=sum(s["status"]=="AVAILABLE" for s in sections.values())
    return {"isin":isin,"retrieved_at":instant.isoformat(),"normalization_version":NORMALIZATION_VERSION,"sections":sections,
            "available_sections":available,"total_sections":len(SECTIONS),
            "notice":"Provider-reported evidence, not independently reconciled with filings. Ratio observation periods may be unspecified. Sector ratios are comparisons, not fair value."}


def _legacy(row):
    if not row or row["status"] not in ("AVAILABLE","PARTIAL") or not row["payload"]:
        return False
    try:
        report=json.loads(row["payload"])
        return report.get("isin")==row["isin"] and report.get("normalization_version")!=NORMALIZATION_VERSION
    except (ValueError,TypeError,AttributeError,KeyError):
        return False


def _refresh_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS automatic_company_refresh_state(
        scope TEXT PRIMARY KEY, observed_at TEXT NOT NULL, outcome TEXT NOT NULL)""")


def refresh(snapshot, connect, loader=company_research, instant=None, *, explicit_isins=None, followup_isins=()):
    if not snapshot["enabled"] or not permitted():
        return
    instant=instant or datetime.now(timezone.utc)
    outcome=_refresh(snapshot,connect,loader,instant,explicit_isins=explicit_isins,followup_isins=followup_isins)
    scope="FUND" if explicit_isins is not None else "STOCK"
    with closing(connect()) as db,db:
        _refresh_table(db)
        db.execute("""INSERT INTO automatic_company_refresh_state VALUES(?,?,?)
            ON CONFLICT(scope) DO UPDATE SET observed_at=excluded.observed_at,outcome=excluded.outcome
            WHERE automatic_company_refresh_state.observed_at<=excluded.observed_at""",
            (scope,instant.isoformat(),outcome))
    return outcome


def _global_block(rows,instant):
    # A company-specific absence or unsupported field is not a provider outage.
    # The shared HTTP adapter independently enforces actual 429/access backoff.
    cutoff=(instant-timedelta(hours=1)).isoformat()
    for row in rows.values():
        if row["status"]!="UNAVAILABLE" or not cutoff<row["attempted_at"]<=instant.isoformat():
            continue
        try:
            payload=json.loads(row["payload"])
            if any((block or {}).get("diagnostic") in GLOBAL_DIAGNOSTICS
                   for block in payload.get("sections",{}).values()):
                return True
        except (ValueError,TypeError,AttributeError,KeyError):
            continue
    return False

def _retained_sections(previous,isin,key,instant):
    """Keep only exact, still-fresh normalized blocks; never redate a cache hit.

    The annual statement trio is retained as one coherent capture or fetched
    together. A partial annual capture cannot become a mixed-vintage trio.
    """
    if not previous or previous["status"]!="PARTIAL" or not previous["payload"]:
        return {}
    try:
        report=json.loads(previous["payload"])
        if report.get("isin")!=isin or report.get("normalization_version")!=NORMALIZATION_VERSION:
            return {}
        kept={}
        suffix={"profile":"profile","ratios":"key-ratios","income_statement":"income-statement",
                "quarterly_income":"income-statement","balance_sheet":"balance-sheet","cash_flow":"cash-flow",
                "shareholding":"share-holdings","corporate_actions":"corporate-actions","competitors":"competitors"}
        for name in SECTIONS:
            block=report.get("sections",{}).get(name) or {}
            source=block.get("source") or {}
            endpoint="/v2/fundamentals/"+isin+"/"+suffix[name]
            if name=="competitors" and key in ("NSE_EQ|"+isin,"BSE_EQ|"+isin):
                endpoint="/v2/fundamentals/"+key.replace("|","%7C")+"/competitors"
            if block.get("status")!="AVAILABLE" or not block.get("data") or source.get("provider")!="UPSTOX" or source.get("endpoint")!=endpoint:
                continue
            try: stamp=datetime.fromisoformat(source["retrieved_at"])
            except (ValueError,TypeError,KeyError):continue
            if stamp.tzinfo is not None and instant-timedelta(hours=PARTIAL_REUSE_HOURS)<=stamp<=instant:
                kept[name]=block
        annual=[kept.get(name) for name in ANNUAL_SECTIONS]
        if not all(annual) or len({block["source"]["retrieved_at"] for block in annual if block})!=1:
            for name in ANNUAL_SECTIONS:kept.pop(name,None)
        return kept
    except (ValueError,TypeError,AttributeError,KeyError,OverflowError):
        return {}

def _merge_refresh(report,retained,instant):
    # No successful new section means no current report is promoted. Existing
    # historical archive policy continues independently.
    if not retained or not report["available_sections"]:
        return report
    sections={**report["sections"],**retained}
    stamps=[datetime.fromisoformat(block["source"]["retrieved_at"]) for block in sections.values()
            if block.get("status")=="AVAILABLE" and block.get("data")]
    return {**report,"sections":sections,
            "retrieved_at":min(stamps).isoformat(),"last_refresh_at":instant.isoformat(),
            "available_sections":len(stamps),"reused_sections":sorted(retained),
            "notice":report["notice"]+" Retained sections preserve their original retrieval dates; report freshness uses the oldest available section."}

def _refresh(snapshot, connect, loader, instant, *, explicit_isins=None, followup_isins=()):
    stamp=instant.isoformat()
    candidates={}
    fip_items=list(identify_fip_priority(snapshot,instant)) if explicit_isins is None else []
    fip_order={isin:index for index,(_,isin) in enumerate(fip_items)}
    for item,isin in identify_priority(snapshot,instant,fip_items=fip_items):
        # Exact public discovery venue/ISIN; no name matching.
        if isin not in candidates or item["exchange"]=="NSE":
            candidates[isin]=item["exchange"]+"_EQ|"+isin
    if explicit_isins is not None:
        # The documented fundamentals adapter accepts ISIN without an exchange key.
        # This input is used only for bounded, public, exact as-filed fund equities.
        candidates={i:None for i in explicit_isins[:200] if isinstance(i,str) and re.fullmatch(r"INE[A-Z0-9]{9}",i)}
    sample={};emerging=set();comparable={}
    if explicit_isins is None:
        for exchange,isin in identify_sample(snapshot,instant):
            if isin not in sample or exchange=="NSE":
                sample[isin]=exchange+"_EQ|"+isin
        from . import emerging_opportunities, qsa_functional
        emerging=emerging_opportunities.recovery_order(snapshot,instant.astimezone(ZoneInfo("Asia/Kolkata")).date())
        comparable=qsa_functional.comparable_observations(snapshot,instant)
    # The public scheduler supplies only matured frozen earnings publications.
    # Private and fund-only calls cannot enter this rotation.
    followups={i:None for i in followup_isins[:100] if isinstance(i,str) and ISIN.fullmatch(i)} if explicit_isins is None and snapshot.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY" else {}
    if not candidates and not sample and not followups:
        return "NO_CANDIDATES"
    with closing(connect()) as db, db:
        _table(db)
        rows={r["isin"]:r for r in db.execute("SELECT isin,attempted_at,next_attempt_at,status,payload FROM automatic_company_evidence")}
        # Avoid repeated requests across the universe when the provider rejects access.
        if _global_block(rows,instant):
            return "PROVIDER_COOLDOWN"
        priority={isin:i for i,isin in enumerate(candidates)} if explicit_isins is not None else fip_order
        def due_now(i):
            return i not in rows or rows[i]["next_attempt_at"]<=stamp
        # Oldest attempted first prevents starvation. Among never-attempted or
        # equally old identities use strict FIP rank as the tie-breaker.
        due=sorted((isin for isin in candidates if due_now(isin)),
                   key=lambda isin:(isin not in fip_order if explicit_isins is None else False,
                                    rows[isin]["attempted_at"] if isin in rows else "",
                                    priority.get(isin,len(fip_order) if explicit_isins is None else 0),isin))
        broad=False
        streak=0
        if explicit_isins is None:
            rotation=db.execute("SELECT priority_streak FROM automatic_company_rotation WHERE scope='STOCK'").fetchone()
            streak=rotation["priority_streak"] if rotation else 0
            peers={} if snapshot.get("scope")=="HELD_STOCK_RESEARCH_ONLY" else peer_candidates(rows,candidates,instant)
            peer_due=sorted((i for i in peers if due_now(i)),
                            key=lambda i:(rows[i]["attempted_at"] if i in rows else "",i))
            sample_due=sorted((i for i in sample if i not in candidates and i not in peers and due_now(i)),
                              key=lambda i:(0 if _legacy(rows.get(i)) else 1,
                                            rows[i]["attempted_at"] if i in rows else "",i not in emerging,
                                            i not in comparable,i))
            # Reserve one bounded pass after three priority claims when broad
            # work is due. Never increase the request budget or bypass due gates.
            followup_due=sorted((i for i in followups if due_now(i)),
                key=lambda i:(rows[i]["attempted_at"] if i in rows else "",i))
            if sample_due and (streak>=MAX_PRIORITY_STREAK or not (due or peer_due or followup_due)):
                due=sample_due
                candidates.update(sample)
                broad=True
            elif followup_due and (streak==1 or not (due or peer_due)):
                due=followup_due
                for i in followup_due:candidates.setdefault(i,None)
            elif not due and peer_due:
                due=peer_due
                candidates.update(peers)
        if not due:
            return "NO_DUE_CANDIDATES"
        isin=due[0]
        claim=db.execute("""INSERT INTO automatic_company_evidence VALUES(?,?,?,'RUNNING',NULL)
            ON CONFLICT(isin) DO UPDATE SET attempted_at=excluded.attempted_at,
            next_attempt_at=excluded.next_attempt_at,status='RUNNING',payload=NULL
            WHERE automatic_company_evidence.next_attempt_at<=?""",
            (isin,stamp,(instant+timedelta(hours=6)).isoformat(),stamp))
        if claim.rowcount!=1:
            return "CLAIM_NOT_ACQUIRED"
        previous=rows.get(isin)
        if previous and previous["status"] in ("AVAILABLE","PARTIAL") and previous["payload"]:
            try:
                _archive(db,json.loads(previous["payload"]),isin,instant)
            except (ValueError,TypeError,AttributeError):
                pass
        if explicit_isins is None:
            db.execute("""INSERT INTO automatic_company_rotation VALUES('STOCK',?)
                ON CONFLICT(scope) DO UPDATE SET priority_streak=excluded.priority_streak""",
                (0 if broad else min(MAX_PRIORITY_STREAK,streak+1),))
    try:
        # Selective requests apply to the production adapter only. Existing
        # injected two-argument loaders remain compatible and full-report.
        retained=_retained_sections(previous,isin,candidates[isin],instant) if loader is company_research else {}
        requested=[name for name in SECTIONS if name not in retained]
        raw=loader(isin,candidates[isin],section_names=requested) if retained and requested else loader(isin,candidates[isin])
        report=_merge_refresh(normalize(raw,isin,instant),retained,instant)
        status="AVAILABLE" if report["available_sections"]==len(SECTIONS) else "PARTIAL" if report["available_sections"] else "UNAVAILABLE"
    except Exception:
        report={"isin":isin,"retrieved_at":stamp,"normalization_version":NORMALIZATION_VERSION,
                "available_sections":0,"total_sections":len(SECTIONS),
                "sections":{key:{"status":"UNAVAILABLE","data":None,"source":None,
                    "diagnostic":"COLLECTION_OR_NORMALIZATION_FAILED"} for key in SECTIONS}}
        status="UNAVAILABLE"
    with closing(connect()) as db, db:
        retry=instant+timedelta(hours=24 if status=="AVAILABLE" else 6)
        if status!="UNAVAILABLE":
            # Never let the normal cooldown extend past expiration of retained
            # evidence, otherwise the entire report can disappear unnecessarily.
            expires=datetime.fromisoformat(report["retrieved_at"])+timedelta(hours=FRESH_REPORT_HOURS)
            retry=min(retry,max(instant+timedelta(minutes=5),expires))
        updated=db.execute("""UPDATE automatic_company_evidence SET status=?,payload=?,next_attempt_at=?
            WHERE isin=? AND attempted_at=? AND status='RUNNING'""",
            (status,json.dumps(report,allow_nan=False),
             retry.isoformat(),isin,stamp))
        if updated.rowcount==1 and status!="UNAVAILABLE":
            _archive(db,report,isin,instant)
        db.execute("DELETE FROM automatic_company_evidence WHERE attempted_at<?",((instant-timedelta(days=30)).isoformat(),))
        db.execute("DELETE FROM automatic_company_annual_archive WHERE retrieved_at<?",((instant-timedelta(days=ANNUAL_HISTORY_CACHE_DAYS)).isoformat(),))
        db.execute("DELETE FROM automatic_company_action_archive WHERE event_date<?",((instant.astimezone(ZoneInfo("Asia/Kolkata")).date()-timedelta(days=1100)).isoformat(),))
    return status


def acquisition_status(snapshot,connect,instant):
    """Aggregate local-only diagnostics. No requests, payloads or identifiers."""
    if not snapshot.get("enabled") or not permitted():
        return {"status":"DISABLED_OR_NOT_AUTHORIZED"}
    import sqlite3
    from collections import Counter
    sample={isin for _,isin in identify_sample(snapshot,instant)}
    fip_items=list(identify_fip_priority(snapshot,instant))
    primary={isin for _,isin in identify_priority(snapshot,instant,fip_items=fip_items)}
    fip={isin for _,isin in fip_items}
    stamp=instant.isoformat()
    try:
        with closing(connect()) as db:
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('automatic_company_evidence','automatic_company_refresh_state','automatic_company_annual_archive','automatic_company_rotation')")}
            rows={r["isin"]:r for r in db.execute("SELECT * FROM automatic_company_evidence")} if "automatic_company_evidence" in tables else {}
            archived={}
            if "automatic_company_annual_archive" in tables:
                for row in db.execute("SELECT * FROM automatic_company_annual_archive WHERE retrieved_at BETWEEN ? AND ?",
                                      ((instant-timedelta(days=ANNUAL_HISTORY_CACHE_DAYS)).isoformat(),stamp)):
                    if row["isin"] in sample:
                        try:
                            captured=annual_capture(json.loads(row["payload"]),row["isin"],instant)
                            if captured:
                                archived[row["isin"]]=captured
                        except (ValueError,TypeError,AttributeError):
                            continue
            rotation=db.execute("SELECT priority_streak FROM automatic_company_rotation WHERE scope='STOCK'").fetchone() if "automatic_company_rotation" in tables else None
            outcomes={}
            if "automatic_company_refresh_state" in tables:
                for row in db.execute("SELECT * FROM automatic_company_refresh_state"):
                    if row["scope"] in ("STOCK","FUND") and row["outcome"] in REFRESH_OUTCOMES:
                        observed=datetime.fromisoformat(row["observed_at"])
                        if observed.tzinfo is not None and observed<=instant:
                            outcomes[row["scope"]]={"observed_at":observed.isoformat(),"outcome":row["outcome"]}
        def due(isin):
            return isin not in rows or rows[isin]["next_attempt_at"]<=stamp
        counts=Counter()
        sections=Counter()
        detail=Counter()
        diagnostic_counts={key:Counter() for key in SECTIONS}
        allowed_diagnostics={"NO_PROVIDER_RECORDS","PROVIDER_REQUEST_REJECTED","PROVIDER_HTTP_FAILURE",
            "PROVIDER_ACCESS_REJECTED","PROVIDER_RATE_LIMITED","PROVIDER_RECOVERY_COOLDOWN",
            "PROVIDER_RESPONSE_TOO_LARGE","PROVIDER_SCHEMA_INVALID","UPSTOX_SCHEMA_MISMATCH",
            "PROVIDER_REQUEST_FAILED","RECOVERY_STORAGE_UNAVAILABLE","UPSTOX_TOKEN_MISSING",
            "UPSTOX_RATIO_SCHEMA_INVALID","UNSUPPORTED_OR_EMPTY_NORMALIZED_DATA",
            "UNAVAILABLE_REASON_UNKNOWN","COLLECTION_OR_NORMALIZATION_FAILED"}
        for isin in sample:
            row=rows.get(isin)
            if not row:
                counts["never_attempted"]+=1
                continue
            if row["status"] not in ("AVAILABLE","PARTIAL","UNAVAILABLE","RUNNING"):
                counts["unknown_status"]+=1
                continue
            counts[row["status"].lower()]+=1
            if _legacy(row):
                counts["legacy_reports"]+=1
                if due(isin):
                    counts["due_legacy_reports"]+=1
            if row["status"] not in ("AVAILABLE","PARTIAL","UNAVAILABLE") or not row["payload"]:
                continue
            try:
                report=json.loads(row["payload"])
                retrieved=datetime.fromisoformat(report["retrieved_at"])
                if report.get("isin")!=isin or retrieved.tzinfo is None or not instant-timedelta(hours=24)<=retrieved<=instant:
                    continue
                for key in SECTIONS:
                    block=report["sections"].get(key) or {}
                    if block.get("status")=="UNAVAILABLE":
                        reason=block.get("diagnostic")
                        diagnostic_counts[key][reason if isinstance(reason,str) and reason in allowed_diagnostics else "UNAVAILABLE_REASON_UNKNOWN"]+=1
                if row["status"]=="UNAVAILABLE":
                    continue
                counts["fresh_reports"]+=1
                if report.get("normalization_version")==NORMALIZATION_VERSION:
                    counts["fresh_current_normalization"]+=1
                if report.get("reused_sections"):
                    counts["incremental_reports"]+=1
                for key in SECTIONS:
                    block=report["sections"].get(key) or {}
                    if block.get("status")=="AVAILABLE" and block.get("data"):
                        sections[key]+=1
                        if key in ("income_statement","balance_sheet","cash_flow") and isinstance(block["data"],dict) and block["data"].get("detail_rows"):
                            detail[key]+=1
            except (ValueError,TypeError,AttributeError,KeyError,OverflowError):
                continue
        return {"status":"LOCAL_ACQUISITION_AUDIT","sample_identities":len(sample),
                "primary_identities":len(primary),"fip_priority_identities":len(fip),
                "due_fip_priority":sum(due(i) for i in fip),"due_sample":sum(due(i) for i in sample),
                "due_primary":sum(due(i) for i in primary),"counts":dict(counts),
                "fresh_sections":dict(sections),"fresh_detailed_statements":dict(detail),
                "annual_archive_companies":len(archived),
                "annual_archive_section_counts":dict(Counter(key for capture in archived.values() for key in capture["sections"])),
                "priority_streak":rotation["priority_streak"] if rotation else 0,
                "recent_section_diagnostics":{k:dict(v) for k,v in diagnostic_counts.items() if v},
                "global_company_cooldown":_global_block(rows,instant),
                "last_passes":outcomes,
                "notice":"Latest bounded pass outcomes and validated sample coverage, not full market coverage. A completed scheduler pass may have made no request."}
    except (OSError,sqlite3.Error,ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return {"status":"ACQUISITION_AUDIT_UNAVAILABLE"}


def peer_candidates(rows,primary,instant):
    result={}
    oldest=(instant-timedelta(hours=24)).isoformat()
    latest=instant.isoformat()
    for isin in sorted(primary):
        row=rows.get(isin)
        if not row or row["status"] not in ("AVAILABLE","PARTIAL") or not oldest<=row["attempted_at"]<=latest or not row["payload"]:
            continue
        try:
            report=json.loads(row["payload"])
            if report.get("isin")!=isin:
                continue
            for peer,key in peer_research.selected(report):
                if peer not in primary:
                    result.setdefault(peer,key)
                if len(result)>=peer_research.MAX_ROTATION:
                    return result
        except (ValueError,TypeError,AttributeError):
            continue
    return result


def cached_action_reports(connect,identities,instant):
    """Bounded public exact-ISIN cache read; no network or personal data."""
    if not permitted():
        return {}
    wanted={i for i in identities if isinstance(i,str) and re.fullmatch(r"INE[A-Z0-9]{9}",i)}
    if not wanted or len(wanted)>40000:
        return {}
    try:
        with closing(connect()) as db:
            bounds=((instant-timedelta(hours=24)).isoformat(),instant.isoformat())
            if len(wanted)<=200:
                marks=",".join("?" for _ in wanted)
                rows=db.execute(f"""SELECT isin,payload FROM automatic_company_evidence
                    WHERE isin IN ({marks}) AND status IN ('AVAILABLE','PARTIAL')
                    AND attempted_at BETWEEN ? AND ?""",(*sorted(wanted),*bounds)).fetchall()
            else:
                # Broad snapshot validation: one read of the current cache, no
                # unbounded SQL placeholders and no provider requests.
                rows=[row for row in db.execute("""SELECT isin,payload FROM automatic_company_evidence
                    WHERE status IN ('AVAILABLE','PARTIAL') AND attempted_at BETWEEN ? AND ?""",bounds)
                    if row["isin"] in wanted]
        result={}
        for row in rows:
            try:
                report=json.loads(row["payload"])
                if report.get("isin")==row["isin"]:
                    result[row["isin"]]=report
            except (ValueError,TypeError,AttributeError,KeyError):
                continue
        return result
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return {}
    except __import__("sqlite3").Error:
        return {}


def cached_action_events(connect,identities,instant):
    """Historical positive observations; a missing result is not action clearance.

    Old archive rows cannot provide current company evidence or adjustment
    authorization. Retain crossings across report failures and expiry.
    """
    from . import official_corporate_actions,official_bse_actions
    wanted={i for i in identities if isinstance(i,str) and re.fullmatch(r"INE[A-Z0-9]{9}",i)}
    if not wanted or len(wanted)>40000:return {}
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    first=today-timedelta(days=1101)
    found={}
    # Independent venue grants remain separate from Upstox's company-data rights.
    for adapter in (official_corporate_actions,official_bse_actions):
        try:
            for isin,rows in adapter.events(connect,wanted,instant).items():
                for row in rows:found.setdefault(isin,set()).add((row["date"],row["action_type"]))
        except (OSError,ValueError,TypeError,KeyError,__import__("sqlite3").Error):pass
    if not permitted():
        return {isin:[{"date":day,"action_type":kind} for day,kind in sorted(events)] for isin,events in found.items()}
    # Legacy current reports remain readable before archive population.
    for isin,report in cached_action_reports(connect,wanted,instant).items():
        for event in reported_crossings(report,isin,first,today,instant):
            found.setdefault(isin,set()).add((event["date"],event["action_type"]))
    try:
        with closing(connect()) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='automatic_company_action_archive'").fetchone():
                for row in db.execute("""SELECT isin,event_date,action_type,observed_at FROM automatic_company_action_archive
                    WHERE event_date BETWEEN ? AND ? AND observed_at<=?""",(first.isoformat(),today.isoformat(),instant.isoformat())):
                    if row["isin"] in wanted and row["action_type"] in ("DIVIDEND","BONUS","SPLIT","RIGHTS","OTHER"):
                        try:
                            observed=datetime.fromisoformat(row["observed_at"])
                            day=datetime.fromisoformat(row["event_date"]).date()
                            if observed.tzinfo is None or not first<=day<=observed.astimezone(ZoneInfo("Asia/Kolkata")).date() or observed>instant:continue
                        except (TypeError,ValueError):continue
                        found.setdefault(row["isin"],set()).add((row["event_date"],row["action_type"]))
    except (OSError,ValueError,TypeError,KeyError,AttributeError,__import__("sqlite3").Error):pass
    return {isin:[{"date":day,"action_type":kind} for day,kind in sorted(events)] for isin,events in found.items()}


def _enrich(report,today,instant=None):
    report["financial_trends"]=financial_trends(report,today.year,as_of=today)
    report["quarterly_financials"]=quarterly_financials.summarize(report,today)
    report["reported_earnings"]=earnings_evidence(report,today)
    report["fundamental_quality"]=fundamental_quality(report,today.year)
    report["financial_strength"]=financial_strength(report,today)
    report["earnings_quality"]=earnings_quality(report,today)
    from . import valuation_scenarios
    report.pop("valuation_sensitivity",None)
    if instant is not None:
        report["valuation_sensitivity"]=valuation_scenarios.summarize(report,instant)
    report["ownership_research"]=shareholding_research.summarize(report,today)
    return report


def attach(snapshot,connect,instant=None):
    snapshot["automatic_company_status"]="DISABLED_OR_NOT_AUTHORIZED"
    if not snapshot["enabled"] or not permitted():
        return snapshot
    snapshot["automatic_company_status"]="ENABLED"
    instant=instant or datetime.now(timezone.utc)
    with closing(connect()) as db:
        _table(db)
        rows={r["isin"]:r for r in db.execute("SELECT * FROM automatic_company_evidence WHERE status IN ('AVAILABLE','PARTIAL') AND attempted_at BETWEEN ? AND ?",
              ((instant-timedelta(hours=24)).isoformat(),instant.isoformat()))}
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    # Coverage counts are distinct public identities, not qualified stocks.
    sample_by_exchange={exchange:set() for exchange in ("NSE","BSE")}
    for exchange,isin in identify_sample(snapshot,instant):
        sample_by_exchange[exchange].add(isin)
    for section in snapshot["sections"]:
        if section.get("section") not in sample_by_exchange or section.get("status")!="READY":
            continue
        result=section.get("result") or {}
        if not isinstance(result.get("company_research_universe"),list):
            continue
        sample=sample_by_exchange[section["section"]]
        cached=0
        section_counts={k:0 for k in SECTIONS}
        for isin in sample:
            row=rows.get(isin)
            if not row or not row["payload"]:
                continue
            try:
                report=json.loads(row["payload"])
                stamp=datetime.fromisoformat(report["retrieved_at"])
                if report.get("isin")!=isin or stamp.tzinfo is None or not instant-timedelta(hours=24)<=stamp<=instant:
                    continue
                available=[k for k in SECTIONS if (report.get("sections",{}).get(k) or {}).get("status")=="AVAILABLE"
                           and (report.get("sections",{}).get(k) or {}).get("data")]
                if available:
                    cached+=1
                    for k in available:
                        section_counts[k]+=1
            except (ValueError,TypeError,KeyError,AttributeError):
                continue
        result["company_research_coverage"]={"distinct_eligible_isins":len(sample),"fresh_cached_reports":cached,
            "section_counts":section_counts,"notice":"Distinct eligible public identities in this exchange sample; provider-reported evidence only, not full market coverage or qualified recommendations."}
    # Build bounded sector/industry cohorts from the already cached
    # validated discovery sample, not a fabricated provider competitor list.
    cohort={}
    sample_keys={}
    for exchange,isin in identify_sample(snapshot,instant):
        if isin not in sample_keys or exchange=="NSE":
            sample_keys[isin]=exchange+"_EQ|"+isin
    for isin,key in sample_keys.items():
        row=rows.get(isin)
        if not row or not row["payload"]:
            continue
        try:
            report=json.loads(row["payload"])
            if report.get("isin")==isin and peer_research.fresh_sector(report,instant):
                cohort[isin]=(key,_enrich(report,today,instant))
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
            continue
    # Enrich only primary identities and their explicitly selected one-hop peers.
    primary=list(identify(snapshot))
    wanted={isin for _,isin in primary}
    wanted.update(peer_candidates(rows,wanted,instant))
    reports={}
    for isin in wanted:
        row=rows.get(isin)
        if row and row["payload"]:
            try:
                report=json.loads(row["payload"])
                stamp=datetime.fromisoformat(report["retrieved_at"])
                if report.get("isin")==isin and stamp.tzinfo and instant-timedelta(hours=24)<=stamp<=instant:
                    reports[isin]=_enrich(report,today,instant)
            except (ValueError,TypeError,AttributeError,KeyError,OverflowError):
                continue
    for isin in {isin for _,isin in primary}:
        report=reports.get(isin)
        if report:
            report["peer_research"]=peer_research.summarize(report,reports)
            report["industry_sample"]=peer_research.industry_sample(report,cohort,instant)
            report["sector_sample"]=peer_research.sector_sample(report,cohort,instant)
    for item,isin in primary:
        if isin in reports:item["company_evidence"]=reports[isin]
    return snapshot
