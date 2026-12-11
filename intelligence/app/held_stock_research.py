"""Held-equity projection over the existing private thesis and public evidence caches."""

from contextlib import closing
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from math import isfinite
import sqlite3
import os
from urllib.error import URLError

from fastapi import HTTPException

from . import (automatic_company_evidence as company, capital_reconciliation, company_venues, corporate_action_normalization,
               financial_strength, financial_trends, finsight_disclosures, fundamental_quality, governance_review,
               integrated_valuation, nse_financial_filings, publisher_integration as publisher,
               qsa_financial_reconciliation, qsa_functional, quarterly_financials, replay_evidence,
               shareholding_research, technical)
from .research_calendar import IST

VERSION="HELD-STOCK-RESEARCH-1"
DOMAINS=("price","history","corporate_actions","technical","annual","quarterly","business_quality",
         "financial_health","ownership","governance","sector_peers","valuation","announcements","news")
MAX_BARS=253


def _domain(status,reason=None,*,source=None,as_of=None,retrieved_at=None,basis=None,data=None):
    return {"status":status,"reason":reason,"source":source,"as_of":as_of,"retrieved_at":retrieved_at,
            "basis":basis,"data":data}


def _number(v):
    return type(v) in (int,float) and isfinite(v)


def _stamp(value):
    try:
        stamp=datetime.fromisoformat(value)
        return stamp if stamp.tzinfo is not None else None
    except (TypeError,ValueError):return None


def listing_rows(rows):
    unique={}
    for row in rows if isinstance(rows,list) else []:
        if not isinstance(row,dict):continue
        instrument=row.get("instrument_id",row.get("id"))
        exchange,isin=row.get("exchange"),row.get("isin")
        if exchange in ("NSE","BSE") and replay_evidence.exact_isin(isin) and type(instrument) is int and instrument>0:
            unique[(exchange,isin,instrument)]={**row,"id":instrument}
    return unique


def _market_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS held_stock_market_evidence(
        exchange TEXT NOT NULL, isin TEXT NOT NULL, instrument_id INTEGER NOT NULL, captured_at TEXT NOT NULL,
        payload TEXT NOT NULL, PRIMARY KEY(exchange,isin,instrument_id))""")


def _session_dates(calendar,exchange,today):
    if not isinstance(calendar,dict) or calendar.get("exchange")!=exchange: return []
    through=(today-timedelta(days=1)).isoformat()
    if calendar.get("through")!=through or not isinstance(calendar.get("days"),list):return []
    values={}
    for row in calendar["days"]:
        day=row["trade_date"]
        if day in values:return []
        values[day]=row["state"]
    special={"NSE":replay_evidence.NSE_LIVE_SPECIAL_DATES,"BSE":replay_evidence.BSE_LIVE_SPECIAL_DATES}[exchange]
    recent=[]
    for offset in range(1,1001):
        day=(today-timedelta(days=offset)).isoformat()
        state=values.get(day)
        if exchange=="NSE" and day in replay_evidence.NSE_MOCK_REVIEW_DATES and state!="CLOSED":break
        if state=="REGULAR" or day in special:recent.append(day)
        elif state!="CLOSED":break
    return recent[::-1]


def _bars(rows,today):
    accepted=[]
    previous=""
    for row in rows if isinstance(rows,list) and len(rows)<=MAX_BARS else []:
        day=row.get("trade_date")
        if not isinstance(day,str) or date.fromisoformat(day)>=today:continue
        o,h,l,c,v=(row.get(key) for key in ("open","high","low","close","volume"))
        basis=row.get("adjustment_status")
        if (day<=previous or not all(_number(x) for x in (o,h,l,c,v)) or l<=0 or l>min(o,c)
                or h<max(o,c) or v<0 or int(v)!=v or basis not in ("ADJUSTED","RAW_UNADJUSTED")
                or row.get("quality_status") not in ("PROVIDER_VALIDATED","VALIDATED_MANUAL")
                or not row.get("source_code") or type(row.get("revision")) is not int or row["revision"]<1):return []
        accepted.append({k:row[k] for k in ("trade_date","open","high","low","close","volume","source_code",
                                           "adjustment_status","revision","quality_status")})
        previous=day
    return accepted


def market_evidence(identity,raw,calendar,instant):
    exchange,isin,instrument_id=identity
    instrument=(raw or {}).get("instrument",{})
    today=instant.astimezone(IST).date()
    if (instrument.get("id"),instrument.get("exchange"),instrument.get("isin"))!=(instrument_id,exchange,isin):
        return {k:_domain("MISSING","MARKET_HISTORY_IDENTITY_MISMATCH") for k in ("price","history","corporate_actions","technical")}
    expected=_session_dates(calendar,exchange,today)
    rows=_bars(raw.get("candles"),today)
    captured=instant.isoformat()
    latest=rows[-1] if rows else {}
    day=latest.get("trade_date")
    current=bool(expected and day==expected[-1])
    # Technical evidence is restricted to the uninterrupted same-source, same-basis calendar tail.
    known=set(expected)
    tail=[]
    if day in known:
        for row,session in zip(reversed(rows),reversed(expected[:expected.index(day)+1])):
            if (row["trade_date"]!=session or row["source_code"]!=latest["source_code"]
                    or row["adjustment_status"]!=latest["adjustment_status"]):break
            tail.append(row)
    tail.reverse()
    source=latest.get("source_code")
    basis=latest.get("adjustment_status")
    action_status="ACTION_CONTEXT_UNAVAILABLE"
    action_rows=[]
    normalized=None
    if tail:
        manifest={"first_date":tail[0]["trade_date"],"last_date":day}
        action_status=replay_evidence.corporate_action_status(instrument,manifest,require_scope=True,today=today)
        context=instrument.get("corporate_action_context")
        if action_status!="ACTION_CONTEXT_UNAVAILABLE":
            for a in json.loads(context):
                if manifest["first_date"]<a["ex_date"]<=day:
                    action_rows.append({k:a[k] for k in ("action_type","ex_date","source_revision") if k in a})
        if basis=="RAW_UNADJUSTED" and action_status=="RECORDED_ACTION_RECONCILIATION_REQUIRED":
            candles=[technical.Candle(r["trade_date"],r["open"],r["high"],r["low"],r["close"],int(r["volume"]),basis,r["revision"]) for r in tail]
            normalized=corporate_action_normalization.preview(candles,instrument,expected_dates=[c.date for c in candles])
    history=_domain("FRESH" if current and len(tail)>=200 else "PARTIAL" if current else "STALE" if rows else "MISSING",
        None if current and len(tail)>=200 else "LIMITED_CONTIGUOUS_DEPTH" if current else
        "EXPECTED_SESSION_NOT_COVERED" if expected else "CALENDAR_UNVERIFIED",
        source=source,as_of=day,retrieved_at=captured,basis=basis,
        data={"bars":rows,"stored_bar_count":len(rows),"contiguous_bar_count":len(tail),
              "registry_symbol":instrument.get("symbol"),"expected_session":expected[-1] if expected else None,
              "previous_session":expected[-2] if len(expected)>1 else None})
    action=_domain("PARTIAL" if action_status!="ACTION_CONTEXT_UNAVAILABLE" else "MISSING",action_status,
        source="LOCAL_CORPORATE_ACTION_RECORDS",as_of=day,retrieved_at=captured,basis=basis,
        data={"recorded_actions":action_rows,"known_action_preview":normalized,
              "recorded_capital_actions":capital_reconciliation.local_events(instrument)})
    analysis=_domain("MISSING","INSUFFICIENT_COMPARABLE_SESSIONS",as_of=day)
    start=max((a["ex_date"] for a in action_rows),default="")
    safe_tail=[r for r in tail if r["trade_date"]>=start]
    if len(safe_tail)>=21 and action_status!="ACTION_CONTEXT_UNAVAILABLE":
        candles=[technical.Candle(r["trade_date"],r["open"],r["high"],r["low"],r["close"],int(r["volume"]),basis,r["revision"]) for r in safe_tail]
        values={k:v[-1] for k,v in technical.compute(candles).items() if v and v[-1] is not None}
        analysis=_domain("FRESH" if current and len(safe_tail)>=200 else "PARTIAL" if current else "STALE",
            None if len(safe_tail)>=200 else "SHORTER_CONTIGUOUS_HISTORY",source=source,as_of=day,retrieved_at=captured,basis=basis,
            data={"methodology":"ATLAS_DAILY_TECHNICAL","session_count":len(safe_tail),"indicators":values,
                  "price_levels":technical.levels(candles)})
    elif len(tail)>=21:
        analysis=_domain("WITHHELD",action_status,as_of=day,source=source,basis=basis)
    price=_domain("MISSING","RAW_MARK_REQUIRED",as_of=day)
    if latest.get("quality_status")=="PROVIDER_VALIDATED" and basis=="RAW_UNADJUSTED":
        previous=tail[-2]["close"] if len(tail)>1 and action_status=="NO_RECORDED_CROSSING_ACTION" else None
        price=_domain("FRESH" if current else "STALE",None if current else "EXPECTED_SESSION_NOT_COVERED",
                      source=source,as_of=day,retrieved_at=captured,basis="PROVIDER_VALIDATED_RAW_CLOSE",
                      data={"amount_inr":latest["close"],"previous_close_inr":previous})
    return {"price":price,"history":history,"corporate_actions":action,"technical":analysis}


def refresh_market(rows,connect,loader,instant):
    identities=listing_rows(rows)
    calendars={}
    captured=instant.isoformat()
    for identity in identities:
        exchange,_,instrument_id=identity
        try:
            if exchange not in calendars:
                calendars[exchange]=loader(f"/api/v1/market-data/strategy-calendar?exchange={exchange}")
            raw=loader(f"/api/v1/market-data/instruments/{instrument_id}/candles?limit={MAX_BARS}")
            domains=market_evidence(identity,raw,calendars[exchange],instant)
        except (HTTPException,OSError,URLError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
            continue
        with closing(connect()) as db,db:
            _market_table(db)
            db.execute("""INSERT INTO held_stock_market_evidence VALUES(?,?,?,?,?)
                ON CONFLICT(exchange,isin,instrument_id) DO UPDATE SET captured_at=excluded.captured_at,payload=excluded.payload
                WHERE held_stock_market_evidence.captured_at<=excluded.captured_at""",
                (*identity,captured,json.dumps(domains,allow_nan=False)))
    with closing(connect()) as db,db:
        _market_table(db)
        for row in db.execute("SELECT exchange,isin,instrument_id FROM held_stock_market_evidence").fetchall():
            if tuple(row) not in identities:
                db.execute("DELETE FROM held_stock_market_evidence WHERE exchange=? AND isin=? AND instrument_id=?",tuple(row))


def _mark(identity,market,closes,live,instant):
    exchange,isin,_=identity
    history=market["history"].get("data") or {}
    key=exchange+"_EQ|"+isin
    quote=live.get(key,{})
    traded=_stamp(quote.get("as_of"))
    if quote.get("instrument_key")==key and traded and timedelta(0)<=instant-traded<=timedelta(seconds=15):
        amount=quote.get("price")
        previous=quote.get("previous_close")
        if _number(amount) and amount>0:
            return _domain("FRESH",source="UPSTOX_V3_STREAM",as_of=traded.isoformat(),retrieved_at=instant.isoformat(),
                           basis="LIVE_QUOTE",data={"amount_inr":amount,
                           "previous_close_inr":previous if _number(previous) and previous>0 else None})
    if exchange=="NSE" and market["history"]["status"] not in ("PENDING","STALE_CAPTURE"):
        day=history.get("expected_session")
        if day:
            values,digest,stamp=closes(day)
            ref=(isin,history.get("registry_symbol"))
            if ref in values:
                prev=history.get("previous_session")
                previous=closes(prev)[0].get(ref) if prev else None
                return _domain("FRESH",source="NSE_UDIFF_FINAL",as_of=day,retrieved_at=stamp,basis="OFFICIAL_NSE_FINAL_CLOSE",
                    data={"amount_inr":values[ref],"previous_close_inr":previous,"source_sha256":digest,
                          "source_url":company_venues.final_close_url(date.fromisoformat(day))})
    return market["price"]


def _filing_domain(value,fields,comparison=None):
    return _domain("FRESH",source=value.get("source_url"),as_of=value.get("period"),retrieved_at=value.get("retrieved_at"),
        basis="ISSUER_REPORTED_CONSOLIDATED_INR_CRORE",data={k:value.get(k) for k in fields}|{
            "source_sha256":value.get("source_sha256"),"audit_opinion":value.get("audit_opinion"),
            "board_approval_date":value.get("board_approval_date"),"reconciliation":comparison})


def issuer_domains(isin,private,annual_reports,quarter_reports,native_pledges,alternate,mark,action_events,instant,*,venue_actions=None):
    from . import finsight_reviewed_events, official_announcement_leads, reviewed_valuation_assumptions, valuation_scenarios
    today=instant.astimezone(IST).date()
    original=private.get("company_evidence") or {}
    provider=qsa_functional.provider_report(original,isin,instant)
    sections=provider["sections"]
    domains={k:_domain("MISSING","AUTHORIZED_EVIDENCE_REQUIRED") for k in DOMAINS[4:]}

    def report(name,section,data,period=None):
        block=sections.get(section,{}).get("source",{})
        if data and block:
            domains[name]=_domain("PARTIAL",source=block["endpoint"],as_of=period,retrieved_at=block["retrieved_at"],
                                  basis="UPSTOX_PROVIDER_REPORTED",data=data)

    for objective,valid,values in (("ANNUAL_AUDITED",publisher.valid_annual,annual_reports),
                                  ("QUARTERLY_FILING",publisher.valid_quarter,quarter_reports)):
        for receipt in publisher.select(alternate,isin,objective,instant):
            value=publisher.statement(receipt,today)
            if value and valid(value,today):values.append(value)
    reconciliation=qsa_financial_reconciliation.reconcile(provider,annual_reports,isin,today)
    annual_value=next((item for item in annual_reports if item["source_sha256"]==reconciliation.get("issuer_source_sha256")),None)
    quarter_value=max(quarter_reports,key=lambda v:(v["period"],v["retrieved_at"]),default=None)
    quarter_conflict=any(publisher.conflicts(quarter_value,v) for v in quarter_reports)
    if quarter_conflict:
        quarter_value=None
    trends=financial_trends.summarize(provider,today.year,as_of=today)
    reported_quarter=quarterly_financials.summarize(provider,today)
    income_periods=[v["latest_period"] for v in trends["items"] if v["section"]=="income_statement"]
    if income_periods:
        report("annual","income_statement",trends,max(income_periods))
    if reported_quarter.get("items"):
        report("quarterly","quarterly_income",reported_quarter,reported_quarter.get("latest_period"))
    if annual_value:
        domains["annual"]=_filing_domain(annual_value,("year_to_date","reported_share_inputs","annual_balance_sheet","cash_flow_ytd"),reconciliation)
        matches={v["metric"]:v.get("matching_concepts",[]) for v in reconciliation.get("comparisons",[])}
        if "REVENUE" in matches.get("REVENUE",[]) and "NET_PROFIT" in matches.get("NET_PROFIT",[]):
            domains["annual"]["data"]["provider_comparisons"]=trends
    elif reconciliation.get("status")=="ISSUER_SOURCE_CONFLICT":
        domains["annual"]=_domain("WITHHELD","CONFLICTING_ANNUAL_FILINGS",data=reconciliation)
    if quarter_value:
        domains["quarterly"]=_filing_domain(quarter_value,("quarter","year_to_date","reported_share_inputs","interim_balance_sheet","cash_flow_ytd"))
        if reported_quarter.get("latest_period")==quarter_value["period"]:
            comparison=nse_financial_filings.compare(quarter_value,{"isin":isin,"quarterly_financials":reported_quarter})
            domains["quarterly"]["data"]["provider_reconciliation"]=comparison
            matches=(comparison.get("profit_comparison") or {}).get("matching_bases",[])
            if comparison.get("status")=="WITHIN_ILLUSTRATIVE_TOLERANCE" and "NET_PROFIT" in matches:
                domains["quarterly"]["data"]["provider_comparisons"]=reported_quarter
    elif quarter_conflict:
        domains["quarterly"]=_domain("WITHHELD","CONFLICTING_QUARTERLY_FILINGS")

    profile=(sections.get("profile") or {}).get("data") or {}
    quality=fundamental_quality.summarize(provider,today.year)
    report("business_quality","profile",{"profile":profile,"quality":quality} if profile else None,
           max(income_periods,default=None))
    health=financial_strength.summarize(provider,today)
    balance_points=health["liquidity"]+health["long_term_borrowings"]
    health_points=balance_points+health["cash_flows"]
    if health_points:
        report("financial_health","balance_sheet" if balance_points else "cash_flow",health,
               max(v["period"] for v in health_points))
    if annual_value and (annual_value.get("annual_balance_sheet") or annual_value.get("cash_flow_ytd")):
        domains["financial_health"]=_filing_domain(annual_value,("annual_balance_sheet","cash_flow_ytd","year_to_date"),reconciliation)
        domains["financial_health"]["data"]["provider_trends"]=health
    ownership=shareholding_research.summarize(provider,today)
    report("ownership","shareholding",ownership if ownership.get("categories") else None,ownership.get("latest_period"))
    capital_receipts=publisher.select(alternate,isin,"SHARE_CAPITAL",instant)
    native_pledge=max(native_pledges,key=lambda v:(v["period"],v["retrieved_at"]),default=None)
    native_conflict=bool(native_pledge and any(row["period"]==native_pledge["period"] and
        (publisher.pledge_fields(row)!=publisher.pledge_fields(native_pledge) or row.get("share_capital")!=native_pledge.get("share_capital"))
        for row in native_pledges))
    pledge,pledge_conflict=publisher.latest_pledge(capital_receipts,isin,today,native=native_pledge)
    share,share_conflict=publisher.latest_share(capital_receipts,today)
    if native_conflict:pledge,share,pledge_conflict,share_conflict=None,None,True,True
    if not share and not share_conflict and native_pledge:
        share=native_pledge
    governance=governance_review.assess({"isin":isin,"independent_pledge_evidence":pledge,
        "independent_financial_evidence":quarter_value},provider,today)
    disclosure_report=finsight_disclosures.current(alternate,isin,instant)
    disclosures=disclosure_report["groups"]
    governance["official_disclosures"]=disclosures.get("GOVERNANCE_FILING",{}).get("receipts",[])
    if pledge_conflict or share_conflict or quarter_conflict or reconciliation.get("status")=="ISSUER_SOURCE_CONFLICT":
        domains["governance"]=_domain("WITHHELD","CONFLICTING_ISSUER_EVIDENCE",data=governance)
    elif pledge or governance["official_disclosures"] or ownership.get("categories") or governance["findings"]:
        shareholding_source=sections.get("shareholding",{}).get("source",{})
        evidence=pledge or quarter_value or {}
        domains["governance"]=_domain("PARTIAL","GOVERNANCE_EVIDENCE_INCOMPLETE",
            source=evidence.get("source_url") or shareholding_source.get("endpoint"),
            as_of=evidence.get("period") or ownership.get("latest_period"),
            retrieved_at=evidence.get("retrieved_at") or shareholding_source.get("retrieved_at"),data=governance)

    report("sector_peers","profile",{"sector":profile.get("sector"),"industry":profile.get("industry"),
        "sector_comparisons":quality.get("sector_comparisons"),"peers":original.get("peer_research"),
        "sector_benchmark_key":private.get("sector_benchmark_key")}
        if profile.get("sector") or profile.get("industry") else None)
    official=disclosures.get("COMPANY_ANNOUNCEMENT",{}).get("receipts",[])
    leads=official_announcement_leads.current(alternate,isin,instant)
    news=private.get("news_evidence") or {}
    if official or leads.get("events"):
        domains["announcements"]=_domain("PARTIAL",source="AUTHORIZED_EXCHANGE_DISCLOSURES",retrieved_at=instant.isoformat(),
            basis="DOCUMENTS_AND_SEPARATELY_LABELLED_LEADS",data={"official":official,"leads":leads,
             "independent_events":finsight_reviewed_events.assess(isin,disclosure_report,news,instant)["assessments"]})
    articles=news.get("articles")
    if articles:
        domains["news"]=_domain("PARTIAL",source="AUTHORIZED_COMPANY_NEWS",as_of=articles[0].get("published_at"),
            retrieved_at=news.get("retrieved_at"),basis="REPORTED_MEDIA",data=news)

    provider_valuation=valuation_scenarios.summarize(provider,instant) if sections else {}
    sector=" ".join(str(profile.get(k) or "").casefold() for k in ("sector","industry"))
    relative=quality["valuation"]["comparisons"]
    provider_sensitivity=(provider_valuation if provider_valuation.get("historical_periods") and sector and
        not any(word in sector for word in ("bank","financial","insurance","lending","nbfc")) else None)
    if relative or provider_sensitivity:
        report("valuation","ratios" if relative else "cash_flow",{"reported_relative_observations":relative,
              "provider_cash_stream_sensitivity":provider_sensitivity})
        domains["valuation"]["reason"]="INDEPENDENT_VALUATION_BASIS_REQUIRED"
    if annual_value and not quarter_conflict and not share_conflict:
        iv=integrated_valuation
        alternate_annual=annual_value.get("acquisition_method")==publisher.VERSION
        alternate_share=bool(share and share.get("acquisition_method")==publisher.VERSION)
        quote=None
        if mark.get("status")=="FRESH" and mark.get("basis") in ("OFFICIAL_NSE_FINAL_CLOSE","PROVIDER_VALIDATED_RAW_CLOSE"):
            price_data=mark["data"]
            quote={"isin":isin,"exchange":mark.get("exchange"),"status":mark["basis"],"price_inr":price_data["amount_inr"],"price_date":mark["as_of"],
                   "source":mark["source"],"source_sha256":price_data.get("source_sha256"),"qualified":False}
        checkpoints=iv.reported_balance_checkpoints(annual_value,quarter_value,quote,today,
            alternate=alternate_annual or bool(quarter_value and quarter_value.get("acquisition_method")==publisher.VERSION)) if quarter_value and quote else None
        packet=iv.source_bound_input_packet(annual_value,share or {},quote,today,balances=checkpoints,
                                            alternate=alternate_annual,alternate_share=alternate_share)
        sensitivity=qsa_functional.cash_sensitivity(annual_reports,reconciliation,isin,instant)
        review=iv.reviews(today=today).get(isin) if iv.iv.permitted() else None
        reviewed=None
        if review and share and quote:
            actions=capital_reconciliation.merge_events(action_events or [],[venue_actions or {}],date.fromisoformat(quote["price_date"]))
            policy=reviewed_valuation_assumptions.read(today) if review.get("sector_type")!="FINANCIAL" else (
                reviewed_valuation_assumptions.read(today,reviewed_valuation_assumptions.FINANCIAL_PATH,sector_type="FINANCIAL"))
            reviewed=iv.calculate(review,annual_value,share,quote,actions,today,checkpoints=checkpoints,
                assumption_policy=policy,alternate=alternate_annual,alternate_share=alternate_share,interim=quarter_value)
        domains["valuation"]=_domain("PARTIAL" if packet or sensitivity else "WITHHELD",
            "SOURCE_BOUND_REVIEW_REQUIRED" if not reviewed or reviewed.get("status")=="AWAITING_EVIDENCE" else reviewed.get("status"),
            source=annual_value.get("source_url"),as_of=annual_value["period"],retrieved_at=annual_value["retrieved_at"],
            basis="OFFICIAL_INPUTS_AND_HISTORICAL_SENSITIVITIES",data={"inputs":packet,"historical_sensitivity":sensitivity,
                 "reported_relative_observations":relative,"provider_cash_stream_sensitivity":provider_sensitivity,
                 "reviewed_scenarios":reviewed})
    return domains


def read(rows,prior_read,connect,public_connect,instant):
    from . import automatic_news, live_events, official_corporate_actions, official_earnings_validation
    identities=listing_rows(rows)
    prior=prior_read(rows,db_connect=connect,instant=instant).get("items",{})
    with closing(connect()) as db:
        _market_table(db)
        markets={tuple(row)[:3]:row for row in db.execute("SELECT exchange,isin,instrument_id,captured_at,payload FROM held_stock_market_evidence")}
        diagnostics={}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nse_filing_diagnostics'").fetchone():
            for record in db.execute("SELECT isin,lane,reason,attempted_at FROM nse_filing_diagnostics"):
                diagnostics[record["isin"],record["lane"]]=record
        old_reports={}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='automatic_company_evidence'").fetchone():
            old_reports={row["isin"]:row["attempted_at"] for row in db.execute(
                "SELECT isin,attempted_at FROM automatic_company_evidence WHERE status IN ('AVAILABLE','PARTIAL')")}
    try:
        annuals,quarters=nse_financial_filings.cached_statement_research(public_connect,instant)
    except (sqlite3.Error,OSError):
        annuals,quarters={},{}
    try:
        private_annuals,private_quarters=nse_financial_filings.cached_statement_research(connect,instant)
    except (sqlite3.Error,OSError):
        private_annuals,private_quarters={},{}
    try:
        with closing(public_connect()) as db:
            pledges=qsa_functional.cached_native_pledges(db,instant)
    except (sqlite3.Error,OSError):
        pledges={}
    with closing(connect()) as db:
        private_pledges=qsa_functional.cached_native_pledges(db,instant)
    alternate=publisher.ledger(instant)
    try:existing_news=automatic_news.read(public_connect,instant)
    except (OSError,sqlite3.Error):existing_news={}
    quoted=live_events.equity_snapshot()
    live={row["instrument_key"]:row for row in quoted["items"]} if quoted.get("status")=="AVAILABLE" else {}
    try:actions=official_corporate_actions.events(public_connect,{i[1] for i in identities},instant)
    except (OSError,sqlite3.Error):actions={}
    cache={}
    def closes(day):
        if day not in cache:cache[day]=company_venues.cached_final_close(public_connect,date.fromisoformat(day),instant)
        return cache[day]
    out={}
    for exchange,isin,instrument in identities:
        identity=(exchange,isin,instrument)
        saved=markets.get(identity)
        domains={k:_domain("PENDING","WAITING_FOR_HELD_EVIDENCE_REFRESH") for k in DOMAINS[:4]}
        if saved:
            stamp=_stamp(saved["captured_at"])
            if stamp and stamp<=instant:
                domains=json.loads(saved["payload"])
                history=domains["history"].get("data") or {}
                licensed=all(os.getenv(name,"false").lower()=="true" for name in (
                    "MARKET_DATA_USAGE_RIGHTS_CONFIRMED","MARKET_DATA_ENTITLEMENT_CONFIRMED"))
                if stamp.astimezone(IST).date()!=instant.astimezone(IST).date() or instant-stamp>timedelta(hours=2):
                    domains={k:{**v,"status":"STALE_CAPTURE","reason":"HELD_MARKET_REFRESH_OVERDUE"} for k,v in domains.items()}
                if not licensed and any(b.get("source_code")=="UPSTOX" for b in history.get("bars",[])):
                    domains={k:_domain("WITHHELD","MARKET_DATA_RIGHTS_NOT_CURRENT") for k in domains}
                    if stamp.astimezone(IST).date()==instant.astimezone(IST).date() and instant-stamp<=timedelta(hours=2):
                        domains["history"]["data"]={k:history.get(k) for k in ("registry_symbol","expected_session","previous_session")}
        domains["price"]={**_mark(identity,domains,closes,live,instant),"exchange":exchange}
        private=dict(prior.get(exchange+":"+isin,{}))
        cached_news=existing_news.get(exchange+"_EQ|"+isin)
        if not (private.get("news_evidence") or {}).get("articles") and cached_news and cached_news.get("articles"):
            private["news_evidence"]=cached_news
        try:
            annual_reports=[source[isin] for source in (annuals,private_annuals) if isin in source]
            quarter_reports=[source[isin] for source in (quarters,private_quarters) if isin in source]
            pledge_reports=[source[isin] for source in (pledges,private_pledges) if isin in source]
            domains.update(issuer_domains(isin,private,annual_reports,quarter_reports,
                                          pledge_reports,alternate,domains["price"],actions.get(isin),instant,
                                          venue_actions=domains["corporate_actions"].get("data")))
            field=domains["quarterly"]
            if field["status"]=="FRESH":
                eligible=(official_earnings_validation.quarter_comparisons(reader,source,instant)
                    for reader,source in ((public_connect,quarters.get(isin)),(connect,private_quarters.get(isin)))
                    if source and source.get("source_sha256")==field["data"].get("source_sha256"))
                comparisons=[item for item in eligible if item]
                if comparisons and all(item["items"]==comparisons[0]["items"] for item in comparisons):
                    field["data"]["issuer_comparisons"]=comparisons[0]
                elif comparisons:
                    field["data"]["issuer_comparison_status"]="CONFLICTING_HISTORICAL_ANCHORS"
        except (TypeError,ValueError,KeyError,AttributeError,ArithmeticError,OSError):
            domains.update({k:_domain("MISSING","ISSUER_CACHE_VALIDATION_FAILED") for k in DOMAINS[4:]})
        for domain,lane in (("annual","nse_annual_financial_filings"),("quarterly","nse_financial_filings"),
                            ("governance","nse_pledge_filings")):
            record=diagnostics.get((isin,lane))
            if record and record["reason"]!="AVAILABLE" and domains[domain]["status"] in ("MISSING","PARTIAL"):
                domains[domain]["reason"]=record["reason"]
        old=_stamp(old_reports.get(isin))
        if old and instant-old>timedelta(hours=24):
            for domain in ("annual","quarterly","business_quality","financial_health","ownership","sector_peers","valuation"):
                if domains[domain]["status"]=="MISSING" and domains[domain]["reason"]=="AUTHORIZED_EVIDENCE_REQUIRED":
                    domains[domain]=_domain("STALE","PROVIDER_CAPTURE_EXPIRED",retrieved_at=old.isoformat())
        out[f"{exchange}:{isin}:{instrument}"]={"isin":isin,"exchange":exchange,"instrument_id":instrument,
             "methodology":VERSION,"checked_at":instant.isoformat(),"qualified":False,"domains":domains,
             "local_challenge":private.get("ai_review"),"local_challenge_status":private.get("ai_status")}
    return {"items":out,"status":"ENABLED","methodology":VERSION}
