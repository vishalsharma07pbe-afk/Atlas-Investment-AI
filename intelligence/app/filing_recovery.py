"""Resolve public search leads through the permissioned NSE statement parser."""
from contextlib import closing
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import re

import httpx

from . import nse_financial_filings as filings, research_documents

OBJECTIVES = {"QUARTERLY_FILING", "ANNUAL_AUDITED", "PUBLISHER_CORRECTION"}
STATUS = "REPORTED_ARCHIVE_STATEMENT"
STATEMENT_VERSION = "NSE-RECOVERED-RESEARCH-1"


def pending_targets(snapshot, connect, instant):
    """Use the current normal application sample after its native adapter found a gap."""
    if (not snapshot or snapshot.get("scope") != "PUBLIC_MARKET_RESEARCH_ONLY"
            or snapshot.get("enabled") is not True or not filings.permitted()):
        return {}
    covered, _ = filings._targets(snapshot, instant, {})
    if not covered:
        return {}
    observed = (instant - timedelta(days=7)).isoformat()
    targets = {}
    with closing(connect()) as db:
        filings._table(db)
        for lane, objective in (("nse_financial_filings", "QUARTERLY_FILING"),
                                ("nse_annual_financial_filings", "ANNUAL_AUDITED")):
            rows = db.execute(f"""SELECT isin FROM {lane} WHERE status='UNAVAILABLE'
                                  AND attempted_at BETWEEN ? AND ? ORDER BY attempted_at,isin""",
                              (observed, instant.isoformat()))
            for (identity,) in rows:
                if identity in covered:
                    targets[identity, objective] = 2
    return targets


def _extract(raw, identity, objective, url, today, *, include_statement=False):
    # Use the statement's own reporting window. A citation's title, snippet,
    # filename date and model summary cannot determine the fiscal period.
    if not 0 < len(raw) <= filings.MAX_BYTES:
        raise ValueError("FILING_SIZE")
    parser = filings.Tables()
    parser.feed(raw.decode("utf-8-sig"))
    parser.close()
    statements = [table for table in parser.tables if any(filings.METRICS["revenue"] in row for row in table)
                  and any(filings.METRICS["net_profit"] in row for row in table)]
    if len(statements) != 1:
        raise ValueError("STATEMENT_AMBIGUITY")
    periods = filings.field(statements[0], filings.PERIOD_END, 2)
    if periods[0] != periods[1]:
        raise ValueError("PERIOD_SCOPE")
    period = filings.day(periods[0])
    annual = objective == "ANNUAL_AUDITED"
    record = {**filings.parse(raw, identity, period, today, annual=annual),
              "source_url": url, "source_sha256": sha256(raw).hexdigest()}
    if annual and not filings.annual_document_valid(record, identity, period, url, today):
        raise ValueError("ANNUAL_SCOPE")
    summary = {"identity": identity, "period": period.isoformat(), "objective": objective,
               "units": record["units"], "scope": record["scope"],
               "revenue_crore": record["year_to_date" if annual else "quarter"]["revenue"],
               "audit_opinion": record["audit_opinion"], "status": STATUS, "qualified": False}
    if include_statement:
        return summary, {**record, "acquisition_method": STATEMENT_VERSION,
                         "status": STATUS, "qualified": False}
    return summary


def _load(url):
    with httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as client:
        return filings.fetch(client, url)


def _eligible(db, identity, objective, url, instant):
    lane = "nse_annual_financial_filings" if objective == "ANNUAL_AUDITED" else "nse_financial_filings"
    current = db.execute(f"""SELECT source_url,attempted_at FROM {lane} WHERE isin=? AND status='AVAILABLE'""",
                         (identity,)).fetchone()
    if not current:
        return True
    if objective == "PUBLISHER_CORRECTION":
        return current[0] != url
    window = timedelta(days=30 if objective == "ANNUAL_AUDITED" else 1)
    return current[1] < (instant-window).isoformat()


def _reserve(connect, instant):
    stamp = instant.isoformat()
    interval = timedelta(seconds=filings.INTERVAL)
    with closing(connect()) as db, db:
        filings._table(db)
        db.execute("BEGIN IMMEDIATE")
        block = db.execute("SELECT blocked_until FROM nse_financial_filing_cooldown WHERE singleton=1").fetchone()
        if block and block[0] > stamp:
            return False
        for lane in ("nse_financial_filings", "nse_annual_financial_filings", "nse_audited_capital"):
            if db.execute(f"SELECT 1 FROM {lane} WHERE attempted_at>? OR (status='RUNNING' AND next_due>?) LIMIT 1",
                          ((instant-interval).isoformat(), stamp)).fetchone():
                return False
        db.execute("INSERT OR REPLACE INTO nse_financial_filing_cooldown VALUES (1,?)", ((instant+interval).isoformat(),))
    return True


def refresh(snapshot, connect, instant, loader=_load):
    from . import analyst_source_discovery, company_venues
    if (snapshot.get("scope") != "PUBLIC_MARKET_RESEARCH_ONLY" or snapshot.get("enabled") is not True
            or not filings.permitted() or not analyst_source_discovery.enabled()):
        return False, False
    identities = {identity for identity, venues in company_venues.collect(snapshot, instant).items()
                  if len([v for v in venues if v.get("exchange") == "NSE"]) == 1}
    if not identities:
        return False, False
    scopes = {(identity, objective): 1 for identity in sorted(identities) for objective in sorted(OBJECTIVES)}
    approved = {}
    with closing(connect()) as db:
        filings._table(db)
        for identity, objective, status, urls, stamp, _ in research_documents.search_status(connect, scopes, instant):
            if status != "LEADS_FOUND" or not stamp or not 0 <= instant.timestamp()-stamp <= 86400:
                continue
            for url in analyst_source_discovery.links(json.loads(urls)):
                if filings.valid_url(url) and _eligible(db, identity, objective, url, instant):
                    approved.setdefault(url, set()).add((identity, objective))
    unique = {url: next(iter(target)) for url, target in approved.items() if len(target) == 1}
    if not unique:
        return False, False
    work = research_documents.claim(connect, sorted(identities), instant, unique.__contains__)
    if not work:
        return False, False
    if not _reserve(connect, instant):
        research_documents.defer(connect, work, instant, timedelta(seconds=filings.INTERVAL))
        return False, False
    url = work[0]
    identity, objective = unique[url]
    try:
        raw = loader(url)
        record, statement = _extract(raw, identity, objective, url, instant.astimezone(filings.IST).date(),
                                     include_statement=True)
    except (ValueError, TypeError, KeyError, ArithmeticError, OSError, httpx.HTTPError) as error:
        _, _, blocked = research_documents.retry(error, instant, work[3])
        if blocked:
            with closing(connect()) as db, db:
                db.execute("""UPDATE nse_financial_filing_cooldown SET blocked_until=max(blocked_until,?)
                              WHERE singleton=1""", (blocked.isoformat(),))
        research_documents.finish(connect, work, instant, None, error)
        return True, False
    receipt = {"url": url, "content_type": "text/html", "bytes": len(raw), "sha256": sha256(raw).hexdigest(),
               "retrieved_at": instant.isoformat(), "status": STATUS, "valuation_grade": False,
               "official_extraction": record, "normalized_statement": statement,
               "financial_facts_verified": False}
    return True, research_documents.finish(connect, work, instant, receipt)

def current_statements(connect, identities, instant):
    """Reuse typed leased archive receipts for public research only."""
    from . import analyst_source_discovery
    if not identities or not filings.permitted() or not analyst_source_discovery.enabled():
        return {}, set()
    today = instant.astimezone(filings.IST).date()
    candidates = {}
    conflicts = set()
    for url, _, status, _, _, raw, *_ in research_documents.current(connect, sorted(identities), instant, limit=None):
        if status != "RETRIEVED" or not raw or not filings.valid_url(url):
            continue
        try:
            receipt = json.loads(raw)
            summary = receipt["official_extraction"]
            statement = receipt["normalized_statement"]
            stamp = datetime.fromisoformat(receipt["retrieved_at"])
            identity = summary["identity"]
            objective = summary["objective"]
            period = date.fromisoformat(statement["period"])
            annual = objective == "ANNUAL_AUDITED"
            if (receipt["url"] != url or receipt["status"] != STATUS
                    or receipt["financial_facts_verified"] is not False
                    or receipt["valuation_grade"] is not False
                    or stamp.tzinfo is None or not instant-timedelta(hours=24)<=stamp<=instant
                    or identity not in identities or not filings.exact_isin(identity)
                    or objective not in ("ANNUAL_AUDITED","QUARTERLY_FILING")
                    or statement["isin"] != identity or statement["period"] != summary["period"]
                    or statement["source_url"] != url or statement["source_sha256"] != receipt["sha256"]
                    or not re.fullmatch(r"[a-f0-9]{64}",receipt["sha256"])
                    or statement["parser_revision"] != filings.PARSER_REVISION
                    or statement["status"] != STATUS or statement["qualified"] is not False
                    or statement["acquisition_method"] != STATEMENT_VERSION
                    or statement["scope"] != "CONSOLIDATED" or statement["units"] != "INR_CRORE"
                    or summary["qualified"] is not False or summary["status"] != STATUS
                    or research_documents.targets_for_url(connect,url,instant) != [identity]):
                continue
            if annual:
                if not filings.annual_document_valid(statement,identity,period,url,today):
                    continue
            elif not filings.fresh_period(period,today):
                continue
            if summary["revenue_crore"] != statement["year_to_date" if annual else "quarter"]["revenue"]:
                continue
            key = (identity, annual, period)
            value = {**statement,"retrieved_at":stamp.isoformat()}
            prior = candidates.get(key)
            if prior and (prior["source_sha256"] != value["source_sha256"]
                          or prior["source_url"] != value["source_url"]):
                conflicts.add(key)
            if prior is None or prior["retrieved_at"] < value["retrieved_at"]:
                candidates[key] = value
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
            continue
    result = {}
    blocked = set()
    for identity, annual, period in sorted(candidates, reverse=True):
        lane = (identity,annual)
        if lane in result or lane in blocked:
            continue
        if (identity,annual,period) in conflicts:
            blocked.add(lane)
        else:
            result[lane] = candidates[identity,annual,period]
    return result, blocked
