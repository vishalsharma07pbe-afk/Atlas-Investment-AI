"""Current public research review reminders from existing local snapshots only.

Stable observation identities prevent re-notification on a repeated refresh.
No private holdings, provider requests, forecast, trade or severity calibration.
"""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from math import isfinite
from zoneinfo import ZoneInfo
import re

from . import economic_calendar
from .price_volume_pressure import DOWNSIDE
from .replay_evidence import exact_isin

IST=ZoneInfo("Asia/Kolkata")
FINDINGS={"HIGH_VOLUME_DECLINE_REVIEW":"High-volume decline",
          "HIGH_VOLUME_UPSIDE_REJECTION_REVIEW":"High-volume upside rejection"}

def _stamp(value):
    try:
        result=datetime.fromisoformat(value)
        return result if result.tzinfo is not None else None
    except (TypeError,ValueError):
        return None

def _identity(*parts):
    return "research-"+sha256("|".join(map(str,parts)).encode()).hexdigest()[:40]

def _listing(row,market,day):
    return (row.get("exchange")==market and type(row.get("id")) is int and row["id"]>0
            and isinstance(row.get("symbol"),str) and re.fullmatch(r"[A-Za-z0-9&._ -]{1,40}",row["symbol"])
            and row.get("as_of")==day)

def market_alerts(snapshot,instant):
    if snapshot.get("enabled") is not True:
        return []
    today=instant.astimezone(IST).date()
    alerts={}
    for market in ("NSE","BSE"):
        sections=[s for s in snapshot.get("sections",[]) if s.get("section")==market and s.get("status")=="READY"]
        if len(sections)!=1:
            continue
        section=sections[0]
        stamp=_stamp(section.get("generated_at"))
        if stamp is None or not timedelta(0)<=instant-stamp<=timedelta(hours=24):
            continue
        result=section.get("result") or {}
        coverage=result.get("discovery_coverage") or {}
        day=coverage.get("expected_session")
        try:
            if (coverage.get("calendar_status")!="PUBLISHED_SESSION" or coverage.get("calendar_checked_on")!=today.isoformat()
                or not 1<=(today-date.fromisoformat(day)).days<=4):
                continue
        except (TypeError,ValueError):
            continue
        if stamp.astimezone(IST).date()<date.fromisoformat(day):
            continue
        for row in (result.get("price_volume_review") or {}).get("downside_items",[])[:5]:
            if not _listing(row,market,day) or not exact_isin(row.get("isin")):
                continue
            pressure=row.get("price_volume_pressure") or {}
            if (pressure.get("status")!="OBSERVED_PRICE_VOLUME_ONLY" or pressure.get("as_of")!=day
                or pressure.get("adjustment_status")!="ADJUSTED" or pressure.get("calendar_status")!="LATEST_SESSION_MATCHED_ONLY"):
                continue
            volume,change=pressure.get("relative_volume"),pressure.get("change_percent")
            if any(type(v) not in (int,float) or not isfinite(v) for v in (volume,change)) or volume<2:
                continue
            findings=sorted(set(pressure.get("findings",[]))&DOWNSIDE)
            if not findings:
                continue
            # A single dated listing reminder covers both existing flags.
            ident=_identity("pressure",market,row["id"],row["isin"],day)
            alerts[ident]={"id":ident,"category":"RISK_WARNING",
                "title":row["symbol"]+" · price/volume review",
                "description":", ".join(FINDINGS[f] for f in findings)+f". {market} daily observation {day}; relative volume {volume:g}x and close change {change:g}%. Bounded sample; adjusted volume basis and cause unverified. Not a trading signal.",
                "event_date":day,"published_at":stamp.isoformat(),"source_name":"ATLAS local price-volume research","source_url":None}
        for row in (result.get("breakout_review") or {}).get("items",[])[:5]:
            if not _listing(row,market,day) or not exact_isin(row.get("isin")):
                continue
            follow=row.get("followthrough") or {}
            if follow.get("status")!="OBSERVED_FOLLOWTHROUGH" or follow.get("as_of")!=day or follow.get("adjustment_status")!="ADJUSTED":
                continue
            for event in follow.get("events",[])[:4]:
                if event.get("status")!="REENTRY_OBSERVED" or event.get("reentry_date")!=day or event.get("direction")!="UPSIDE":
                    continue
                try:
                    if not 1<=(date.fromisoformat(day)-date.fromisoformat(event.get("signal_date"))).days<=21:
                        continue
                except (TypeError,ValueError):
                    continue
                ident=_identity("reentry",market,row["id"],row["isin"],event["signal_date"],day)
                alerts[ident]={"id":ident,"category":"RISK_WARNING","title":row["symbol"]+" · breakout re-entry review",
                    "description":f"{market} adjusted daily observations: upside range break {event['signal_date']}, close back through the frozen boundary {day}. Observed re-entry, not a confirmed trap, forecast or trade instruction.",
                    "event_date":day,"published_at":stamp.isoformat(),"source_name":"ATLAS local breakout research","source_url":None}
    return sorted(alerts.values(),key=lambda row:row["id"])[:50]

def calendar_alerts(calendar,instant):
    if calendar.get("status")!="CURRENT_SCHEDULE" or calendar.get("source_url")!=economic_calendar.SOURCE_PAGE:
        return []
    stamp=_stamp(calendar.get("retrieved_at"))
    if stamp is None or not timedelta(0)<=instant-stamp<=timedelta(hours=24):
        return []
    alerts={}
    for event in calendar.get("events",[])[:100]:
        scheduled=_stamp(event.get("scheduled_at"))
        title=event.get("headline")
        event_id=event.get("id")
        if (event.get("status")!="SCHEDULED" or event.get("review_window") is not True or scheduled is None
            or not timedelta(0)<scheduled-instant<=timedelta(hours=24)
            or not isinstance(title,str) or not 8<=len(title)<=240
            or not isinstance(event_id,str) or not re.fullmatch(r"[a-f0-9]{40}",event_id)):
            continue
        ident=_identity("calendar",event_id,scheduled.astimezone(timezone.utc).isoformat())
        alerts[ident]={"id":ident,"category":"MARKET_EVENT","title":("Upcoming release · "+title)[:160],
            "description":f"Official BLS schedule: {title}; scheduled {scheduled.astimezone(IST).strftime('%Y-%m-%d %H:%M')} IST. Times may change. Review relevant exposure; results and market impact are unverified.",
            "event_date":scheduled.astimezone(IST).date().isoformat(),"published_at":stamp.isoformat(),
            "source_name":"ATLAS reminder · US Bureau of Labor Statistics","source_url":economic_calendar.SOURCE_PAGE}
    return sorted(alerts.values(),key=lambda row:row["id"])[:20]

def lifecycle_alerts(report,instant):
    """Only exact public decisions compared to an immutable earlier publication.
    Missing shortlist rows, unavailable policy and missing data alone never
    become a claim of investment impairment. Alerts are historical reminders.
    """
    from . import decision_quality as q, decision_lifecycle as lifecycle
    today=instant.astimezone(IST).date()
    if (report.get("status")!="RESEARCH_AVAILABLE" or report.get("research_date")!=today.isoformat()
        or q.obj(report.get("decision_quality")).get("methodology")!=q.VERSION
        or q.obj(report.get("decision_quality")).get("status") is not None
        or q.obj(report.get("lifecycle_review")).get("methodology")!=lifecycle.VERSION
        or q.obj(report.get("lifecycle_review")).get("status")!="CURRENT_REVIEW"):return []
    groups=[("STOCK",q.rows(report.get("stocks")))]
    groups.extend((g.get("category"),q.rows(g.get("items"))) for g in q.rows(report.get("funds")) if isinstance(g,dict))
    result={};seen=set();duplicates=set()
    for scope,rows in groups:
        for row in rows[:20]:
            if not isinstance(row,dict) or row.get("qualified") is not False:continue
            stock=scope=="STOCK"
            code=row.get("isin" if stock else "identifier");isin=row.get("isin" if stock else "isin_growth")
            if stock:
                if not exact_isin(isin):continue
            elif (scope not in ("LARGE_CAP","MID_CAP","SMALL_CAP") or not isinstance(code,str)
                or not re.fullmatch(r"[1-9][0-9]{5,8}",code) or not isinstance(isin,str)
                or not re.fullmatch(r"INF[A-Z0-9]{9}",isin)):continue
            key=(scope,code,isin)
            if key in seen:duplicates.add(key)
            seen.add(key)
            prior=q.obj(row.get("lifecycle"));quality=q.obj(row.get("decision_quality"))
            change=prior.get("status");published=_stamp(prior.get("published_at"))
            if (change not in ("ADVERSE_CHANGE_REVIEW","EVIDENCE_LOST_REVIEW") or published is None
                or not timedelta(0)<instant-published<=timedelta(days=120)
                or quality.get("methodology")!=q.VERSION or quality.get("state")!=prior.get("current_state")):continue
            if change=="ADVERSE_CHANGE_REVIEW":
                if quality.get("state")!="REVIEW_REQUIRED" or prior.get("original_state") not in ("PRIORITY_RESEARCH","EVIDENCE_INCOMPLETE"):continue
                description="Current public research has an adverse review finding relative to the original published watch. Reassess its evidence before new allocations."
            else:
                if quality.get("state")!="EVIDENCE_INCOMPLETE" or prior.get("original_state")!="PRIORITY_RESEARCH":continue
                description="A previously complete public research case no longer meets its evidence checks. Missing evidence is not proof of business or fund impairment."
            observation=row.get("as_of" if stock else "nav_date")
            if not q.fresh(observation,today,1 if stock else 0,4 if stock else 7):continue
            ident=_identity("decision-lifecycle",scope,code,isin,published.isoformat(),change)
            result[key]={"id":ident,"category":"RISK_WARNING",
                "title":str(code)+" · thesis evidence review",
                "description":description+" Observation "+observation+". Research only; not a sell or buy signal.",
                "event_date":today.isoformat(),"published_at":instant.isoformat(),
                "source_name":"ATLAS local decision lifecycle","source_url":None}
    return sorted((v for k,v in result.items() if k not in duplicates),key=lambda r:r["id"])[:30]
