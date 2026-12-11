"""Functional QSA research: keep observed results distinct from strict certification.

No network, new data entitlement, trading, canonical candle write, imputation,
or change to the existing decision/qualification path. Comparisons are limited
to identical criterion masks, venue, horizon, sector and observation periods.
"""
from contextlib import closing
from datetime import datetime,date,timedelta
from collections import Counter,defaultdict
from math import isfinite,sqrt
from statistics import pstdev
import json
import re
from zoneinfo import ZoneInfo
from . import quant_stock_review as q, qsa_financial_reconciliation as recon
from . import financial_strength as strength, financial_trends as trends
from . import fundamental_quality, shareholding_research, quarterly_financials

VERSION="ATLAS-QSA-FUNCTIONAL-1"
NOTICE=("Descriptive provider-reported and issuer-reported research, not investment qualification. "
        "Missing criteria contribute neither earned nor observed weight; no rescaling to 100. "
        "Comparisons only within identical evidence/sector/session/horizon cohorts. "
        "Undated ratios are snapshot comparisons, not historical P/E, fair value or trade signals.")
DETAIL_FIELDS={
    "income_statement": {"revenue","other income","total revenue","total expenses","profit before tax","tax","profit after tax","gross profit"},
    "balance_sheet": {"non-current assets","current assets","total assets","current liabilities","net current asset","non-current liabilities","equity capital","total equity & liabilities","long term borrowings"},
    "cash_flow": {"profit before tax","income before wc changes","change in assets","change in liabilities","change in wc","cash flow from operations","cash flow from investing","cash flow from financing","total cash flow","cash (start of the year)","cash (end of the year)","proceeds from issue of equity shares","dividends paid","repurchase of equity shares"},
}
SUFFIX={"profile":"profile","ratios":"key-ratios","income_statement":"income-statement","quarterly_income":"income-statement","balance_sheet":"balance-sheet","cash_flow":"cash-flow","shareholding":"share-holdings"}
WEIGHTS={"SOLVENCY":25,"VALUATION":20,"BUSINESS_QUALITY":20,"TECHNICAL":20,"OWNERSHIP":15}
IST=ZoneInfo("Asia/Kolkata")
STATEMENT_RESEARCH_LIMIT = 100

def fresh(value,instant,hours=24):
    try:
        t=datetime.fromisoformat(value)
        return t.tzinfo is not None and instant-timedelta(hours=hours)<=t<=instant
    except (ValueError,TypeError,OverflowError):return False

def provider_report(company,isin,instant):
    """Recompute only authorized current exact-source blocks; never trust a stale derived summary."""
    from .automatic_company_evidence import permitted
    if not permitted() or company.get("isin")!=isin:return {"isin":isin,"sections":{}}
    # The composite timestamp is the oldest retained section, not the
    # timestamp of every new observation in a partial refresh.
    latest=company.get("last_refresh_at") or company.get("retrieved_at")
    if not fresh(latest,instant):return {"isin":isin,"sections":{}}
    sections={}
    for name,suffix in SUFFIX.items():
        block=q.obj(q.obj(company.get("sections")).get(name));source=q.obj(block.get("source"))
        if (block.get("status")=="AVAILABLE" and source.get("provider")=="UPSTOX"
                and source.get("endpoint")==f"/v2/fundamentals/{isin}/{suffix}" and fresh(source.get("retrieved_at"),instant)
                and datetime.fromisoformat(source["retrieved_at"])<=datetime.fromisoformat(latest)):
            sections[name]=block
    return {"isin":isin,"sections":sections,"retrieved_at":company["retrieved_at"],"last_refresh_at":latest}

def details(report,today):
    result=[]
    for section,labels in DETAIL_FIELDS.items():
        data,_=strength._block(report,section)
        for label in sorted(labels):
            values=strength._values(data,"detail_rows",label,today)
            if not values:continue
            p=max(values)
            if (today.year-int(p[:4]))*12+today.month-int(p[5:])>18:continue
            result.append({"statement":section,"metric":label,"period":p,"value_cr":values[p]})
    return result

def fiscal_item(report,key):
    item=q.annual(report,key)
    return {"metric":key,"period":item["latest_period"],"previous_period":item["previous_period"],
            "value_cr":item["latest_value"],"previous_value_cr":item["previous_value"],
            "change_percent":item.get("change_percent")} if item else None

def current_ratio(report,key):
    row=q._ratio(report,key)
    return row if row else {}

def test(code,observed,condition,basis,period=None):
    return {**q._test(code,observed,condition,basis),"period":period}

def sector_test(report,key,direction):
    r=current_ratio(report,key);a=r.get("company");b=r.get("sector")
    if not q.num(a) or not q.num(b):a=b=None
    return {**test(key+"_RELATIVE_TO_REPORTED_SECTOR",a,a is not None and (a<=b if direction=="LOWER" else a>=b),"UNDATED_PROVIDER_SECTOR_COMPARISON"),"sector_reference":b}

def domain(name,criteria):
    unit=WEIGHTS[name]/len(criteria)
    observed=sum(x["status"]!="MISSING" for x in criteria)
    met=sum(x["status"]=="MET" for x in criteria)
    return {"domain":name,"weight":WEIGHTS[name],"observed_weight":round(unit*observed,6),
            "earned_weight":round(unit*met,6),"observed_criteria":observed,"required_criteria":len(criteria),"criteria":criteria}

def cash_sensitivity(annuals,reconciliation,isin,instant):
    """Derive aggregate audited-fiscal cash scenarios without a price/share prerequisite."""
    from . import integrated_valuation as iv, nse_financial_filings as filings, publisher_integration as pub
    today=instant.astimezone(IST).date()
    if reconciliation.get("status") not in ("ISSUER_REPORTED_ONLY","COMPARISON_AVAILABLE") or reconciliation.get("audit_opinion") in recon.BAD_AUDIT_OPINIONS:return None
    h=reconciliation.get("issuer_source_sha256")
    for annual in annuals:
        if annual.get("source_sha256")!=h or annual.get("period")!=reconciliation.get("period") or not fresh(annual.get("retrieved_at"),instant,30*24):continue
        if not recon.valid_annual(annual,isin,today) or annual.get("status")=="REPORTED_AUDITED_INCOME_ONLY":continue
        alternate=annual.get("acquisition_method")==pub.VERSION
        if not alternate and not filings.permitted():continue
        packet=iv.source_bound_input_packet(annual,{},None,today,alternate=alternate)
        if not packet:continue
        cash=q.obj(packet.get("reported_annual_cash_inputs"));operating=q.obj(packet.get("reported_operating_candidates"));income=q.obj(packet.get("reported_annual_income"))
        pbt=income.get("profit_before_tax");tax=income.get("total_tax")
        if (q.num(pbt) and pbt>0 and q.num(tax) and 0<=tax<=pbt
                and all(q.num(operating.get(k)) for k in ("operating_ebit_arithmetic_candidate_cr","working_capital_increase_arithmetic_candidate_cr"))
                and all(q.num(cash.get(k)) for k in ("capex_cr","depreciation_cr"))):
            fcff=operating["operating_ebit_arithmetic_candidate_cr"]*(1-tax/pbt)+cash["depreciation_cr"]-cash["capex_cr"]-operating["working_capital_increase_arithmetic_candidate_cr"]
            if q.num(fcff):packet["annual_fcff_arithmetic_candidate"]={"cash_flow_cr":fcff,"qualified":False}
        result=iv.personal_cash_scenarios(packet,annual,today)
        if result:return result
    return None


def statement_research(snapshot, connect, instant):
    """Display current authorized filings independently of session and company rank."""
    from . import nse_financial_filings as filings, publisher_integration as pub
    if snapshot.get("enabled") is not True or snapshot.get("scope") != "PUBLIC_MARKET_RESEARCH_ONLY":
        return []
    native_annuals, native_quarters = filings.cached_statement_research(connect, instant)
    today = instant.astimezone(IST).date()
    annuals = defaultdict(list, {isin:[row] for isin,row in native_annuals.items()})
    quarters = defaultdict(list, {isin:[row] for isin,row in native_quarters.items()})
    alternate = q.obj(snapshot.get("_trusted_publisher_evidence"))
    objectives = (("ANNUAL_AUDITED", annuals, pub.valid_annual), ("QUARTERLY_FILING", quarters, pub.valid_quarter))
    for objective, target, valid in objectives:
        identities = {r.get("identity") for r in q.rows(alternate.get("receipts")) if isinstance(r,dict)
                      and r.get("objective") == objective and q.exact_isin(r.get("identity"))}
        for isin in sorted(identities)[:STATEMENT_RESEARCH_LIMIT]:
            for receipt in pub.select(alternate, isin, objective, instant):
                typed = pub.statement(receipt, today)
                if typed is not None and valid(typed, today):
                    target[isin].append(typed)
    from . import issuer_fiscal_pdf as fiscal_pdf, provider_fiscal_cash
    pdfs=[r for r in pub.select(alternate,fiscal_pdf.ISIN,"ANNUAL_AUDITED",instant) if r.get("status")==fiscal_pdf.STATUS]
    ids = sorted({*annuals, *quarters, *([fiscal_pdf.ISIN] if pdfs else [])}, key=lambda isin: (
        max([r["retrieved_at"] for r in (*annuals[isin], *quarters[isin])]+[r["retrieved_at"] for r in pdfs if r.get("identity")==isin]), isin), reverse=True)
    provider_reports=provider_fiscal_cash.cached_reports(connect,[isin for isin in ids[:STATEMENT_RESEARCH_LIMIT] if annuals[isin]],instant)
    rows = []
    for isin in ids[:STATEMENT_RESEARCH_LIMIT]:
        if not q.exact_isin(isin):
            continue
        row = {"isin": isin, "annual": None, "quarter": None, "cash_sensitivity": None,
               "conflicts": [], "qualified": False}
        if filings_for_issuer := annuals[isin]:
            reconciled = recon.reconcile({}, filings_for_issuer, isin, today)
            if reconciled.get("status") == "ISSUER_SOURCE_CONFLICT":
                row["conflicts"].append("ANNUAL")
            if reconciled.get("status") == "ISSUER_REPORTED_ONLY":
                annual = next(value for value in filings_for_issuer
                              if value["source_sha256"] == reconciled["issuer_source_sha256"])
                row["annual"] = {"period": reconciled["period"], "retrieved_at": annual["retrieved_at"],
                    "facts_cr": reconciled["issuer_facts"], "source_sha256": annual["source_sha256"],
                    "audit_opinion": reconciled.get("audit_opinion")}
                row["cash_sensitivity"] = cash_sensitivity(filings_for_issuer, reconciled, isin, instant)
                if isin in provider_reports and "FCFF" not in q.obj(q.obj(row["cash_sensitivity"]).get("models")):
                    supported=provider_fiscal_cash.sensitivity(annual,provider_reports[isin],isin,instant)
                    if supported:row["provider_fiscal_fcff"]=supported
        if filings_for_issuer := quarters[isin]:
            quarter = max(filings_for_issuer, key=lambda value:(value["period"], len(q.obj(value.get("quarter"))), value["retrieved_at"]))
            if any(pub.conflicts(value, quarter) for value in filings_for_issuer):
                row["conflicts"].append("QUARTERLY")
            else:
                current = q.obj(quarter.get("quarter"))
                facts = {key: current[key] for key in ("revenue", "net_profit", "owners_profit", "profit_before_tax", "total_tax")
                         if q.num(current.get(key))}
                if facts:
                    row["quarter"] = {"period": quarter["period"], "retrieved_at": quarter["retrieved_at"],
                        "facts_cr": facts, "source_sha256": quarter["source_sha256"], "audit_opinion": quarter.get("audit_opinion")}
        if isin==fiscal_pdf.ISIN and pdfs and not row["conflicts"]:
            # Preserve the independent receipt and model; never splice it into a
            # native source packet or let an older PDF override a newer period.
            if len({r["sha256"] for r in pdfs})==1 and all(r["observation"]==pdfs[0]["observation"] for r in pdfs):
                candidate=fiscal_pdf.sensitivity(pdfs[0],today,annuals[isin])
                if candidate:
                    row["publisher_fiscal_fcff"]=candidate
        if row["annual"] or row["quarter"] or row["conflicts"] or row.get("publisher_fiscal_fcff"):
            rows.append(row)
    return rows


def daily_metrics(payload,row,today,basis):
    """Only after daily_history_sample has accepted the same cached replay."""
    from .portfolio_channel_replay import unpack
    try:
        history=unpack(payload.get("_portfolio_channel_history"))
        manifest=payload["_history_manifest"]
        if not history or [c.date for c in history]!=sorted(manifest["observations"]) or history[-1].date!=payload["as_of"]:return None
        sample=history[-253:]
        closes=[c.close for c in sample]
        changes=[b/a-1 for a,b in zip(closes,closes[1:])]
        if len(closes)!=253 or any(not isfinite(v) or not -1<v<=2 for v in changes):return None
        peak=closes[0];drawdown=0.
        for price in closes:
            peak=max(peak,price);drawdown=min(drawdown,price/peak-1)
        return {"isin":payload["isin"],"instrument_id":row["instrument_id"],"exchange":row["exchange"],"symbol":row["symbol"],
                "as_of":payload["as_of"],"calendar_basis":basis,"history_fingerprint":manifest["digest"],"observations":253,
                "return_252_percent":round(100*(closes[-1]/closes[0]-1),4),"annualized_volatility_percent":round(100*pstdev(changes)*sqrt(252),4),
                "max_drawdown_percent":round(100*drawdown,4),"above_sma200":closes[-1]>sum(closes[-200:])/200,
                "qualified":False}
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError):return None

def comparable_observations(snapshot, instant):
    from . import company_venues
    if snapshot.get("enabled") is not True or snapshot.get("scope") != "PUBLIC_MARKET_RESEARCH_ONLY":
        return {}
    rows = defaultdict(list)
    today = instant.astimezone(IST).date()
    for section in q.rows(snapshot.get("sections")):
        if not isinstance(section,dict):
            continue
        venue = section.get("section")
        result = q.obj(section.get("result"))
        coverage = q.obj(result.get("discovery_coverage"))
        if (venue not in ("NSE","BSE") or section.get("status") != "READY"
                or coverage.get("calendar_status") != "PUBLISHED_SESSION"
                or coverage.get("calendar_checked_on") != today.isoformat()
                or not isinstance(coverage.get("expected_session"),str)):
            continue
        try:
            if not 1 <= (today-date.fromisoformat(coverage["expected_session"])).days <= 4:
                continue
        except ValueError:
            continue
        for observed in q.rows(result.get("company_research_universe"))[:20000]:
            if not isinstance(observed,dict):
                continue
            isin = observed.get("isin")
            sample = q.obj(observed.get("qsa_horizon_sample"))
            if (not sample or not q.exact_isin(isin) or observed.get("exchange") != venue or observed.get("as_of") != coverage["expected_session"]
                    or type(observed.get("id")) is not int or observed["id"] <= 0
                    or observed.get("security_state") in company_venues.SPECIAL or not isinstance(observed.get("symbol"),str)
                    or not isinstance(sample.get("history_fingerprint"),str)
                    or not re.fullmatch(r"[a-f0-9]{64}",sample["history_fingerprint"])
                    or sample.get("price_basis") not in ("ADJUSTED","RAW_UNADJUSTED")):
                continue
            for horizon,horizon_row in q.obj(sample.get("matches")).items():
                if horizon not in ("SWING","SHORT_TERM","LONG_TERM") or not isinstance(horizon_row,dict):
                    continue
                rows[isin].append({**{k:observed[k] for k in ("id","isin","exchange","symbol","as_of")},
                    "horizon":horizon,"review_horizon":horizon,"security_state":observed.get("security_state"),
                    "adjustment_status":sample["price_basis"],"close":sample.get("close"),
                    "replay_evidence_hash":sample["history_fingerprint"],"atr_percent":horizon_row.get("atr_percent"),
                    "rank_components":{"momentum_percent":horizon_row.get("momentum_percent")}})
    return rows


def cached_native_pledges(db,instant):
    """Read exact, currently authorized native aggregate receipts for broad peers."""
    from . import nse_pledge_filings as pledge, publisher_integration as pub
    if not pledge.permitted() or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nse_pledge_filings'").fetchone():
        return {}
    today=instant.astimezone(IST).date()
    result={}
    for row in db.execute("SELECT isin,attempted_at,payload FROM nse_pledge_filings WHERE status='AVAILABLE' AND attempted_at BETWEEN ? AND ?",
                          ((instant-timedelta(days=7)).isoformat(),instant.isoformat())):
        try:
            v=json.loads(row["payload"]);isin=row["isin"]
            period=date.fromisoformat(v["period"])
            if (not q.exact_isin(isin) or v.get("isin")!=isin or not pledge.archive_url(v.get("source_url"))
                or not v["source_url"].endswith(".html") or not fresh(row["attempted_at"],instant,7*24)
                or pledge.quarter(period.strftime("%d-%b-%Y"),today)!=period
                or not pub.digest(v.get("source_sha256")) or pub.pledge_fields(v) is None):
                continue
            result[isin]={**v,"retrieved_at":row["attempted_at"],"status":"REPORTED_QUARTERLY_AGGREGATE",
                          "qualified":False,"notice":pledge.NOTICE}
        except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError):continue
    return result


def comparable_reports(snapshot, connect, instant):
    """Reuse fresh cached issuer reports beyond the top-five watch slots."""
    from . import automatic_company_evidence as cache, nse_financial_filings as filings, publisher_integration as pub
    if not cache.permitted():
        return {}
    rows = comparable_observations(snapshot,instant)
    if not rows:
        return {}
    today = instant.astimezone(IST).date()
    annuals,quarters = filings.cached_statement_research(connect,instant)
    alternate = q.obj(snapshot.get("_trusted_publisher_evidence"))
    supplemental = {}
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='automatic_company_evidence'").fetchone():
            return {}
        native_pledges=cached_native_pledges(db,instant)
        entries = db.execute("""SELECT isin,payload FROM automatic_company_evidence WHERE status IN ('AVAILABLE','PARTIAL')
            AND attempted_at BETWEEN ? AND ? ORDER BY attempted_at DESC,isin""",
            ((instant-timedelta(hours=24)).isoformat(),instant.isoformat()))
        for entry in entries:
            isin = entry["isin"]
            if isin not in rows:
                continue
            try:
                source = provider_report(json.loads(entry["payload"]),isin,instant)
                if not source["sections"]:
                    continue
                source["financial_trends"] = trends.summarize(source,today.year,as_of=today)
                annual = annuals.get(isin)
                quarter = quarters.get(isin)
                observed = {"ANNUAL_AUDITED":[annual] if annual else [],"QUARTERLY_FILING":[quarter] if quarter else []}
                for objective,statements in observed.items():
                    for receipt in pub.select(alternate,isin,objective,instant):
                        typed = pub.statement(receipt,today)
                        if typed:
                            statements.append(typed)
                annual_review = recon.reconcile(source,observed["ANNUAL_AUDITED"],isin,today)
                quarter_sources = observed["QUARTERLY_FILING"]
                findings = ["CONFLICTING_FINANCIAL_FILING_EVIDENCE"] if any(
                    pub.conflicts(a,b) for i,a in enumerate(quarter_sources) for b in quarter_sources[i+1:]) else []
                pledge,pledge_conflict=pub.latest_pledge(pub.select(alternate,isin,"SHARE_CAPITAL",instant),isin,today,native=native_pledges.get(isin))
                if pledge_conflict:findings.append("CONFLICTING_PLEDGE_FILING_EVIDENCE")
                factor = {**q.summarize(source,pledge,rows[isin],today),"financial_reconciliation":annual_review}
                supplemental[isin] = {"isin":isin,"qualified":False,"company_evidence":source,
                    "independent_pledge_evidence":pledge,"observations":rows[isin],"quantitative_factor_review":factor,"review_findings":findings}
            except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError):
                continue
            if len(supplemental) == STATEMENT_RESEARCH_LIMIT:
                break
    return supplemental


def summarize(snapshot,instant,*,supplemental=None):
    base={"methodology":VERSION,"status":"NO_CURRENT_RESEARCH","items":[],"daily_adjusted_samples":[],"qualified":False,"notice":NOTICE}
    if snapshot.get("enabled") is not True or snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY":return base
    today=instant.astimezone(IST).date()
    current={}
    for section in q.rows(snapshot.get("sections")):
        if not isinstance(section,dict) or section.get("section") not in ("NSE","BSE") or section.get("status")!="READY":continue
        coverage=q.obj(q.obj(section.get("result")).get("discovery_coverage"))
        if coverage.get("calendar_checked_on")==today.isoformat() and coverage.get("calendar_status")=="PUBLISHED_SESSION":current[section["section"]]=coverage.get("expected_session")
    items=[];cohorts=defaultdict(list)
    primary = q.obj(q.obj(snapshot.get("company_reports")).get("items"))
    companies = {**primary, **{isin:company for isin,company in (supplemental or {}).items() if isin not in primary}}
    for isin,company in list(companies.items())[:100]:
        if not isinstance(company,dict) or not q.exact_isin(isin) or company.get("isin")!=isin or company.get("qualified") is not False:continue
        findings=q.rows(company.get("review_findings"));factor=q.obj(company.get("quantitative_factor_review"))
        reconciliation=q.obj(factor.get("financial_reconciliation"))
        financial_conflict=bool(recon.conflict_codes(reconciliation,factor.get("quarterly_reconciliation"),native_conflict="CONFLICTING_FINANCIAL_FILING_EVIDENCE" in findings) or reconciliation.get("audit_opinion") in recon.BAD_AUDIT_OPINIONS or "CONFLICTING_COMPANY_SOURCE_CAPTURE" in findings)
        ownership_conflict="CONFLICTING_PLEDGE_FILING_EVIDENCE" in findings
        report=provider_report(q.obj(company.get("company_evidence")),isin,instant)
        report["financial_trends"]=trends.summarize(report,today.year,as_of=today)
        report["fundamental_quality"]=fundamental_quality.summarize(report,today.year)
        report["ownership_research"]=shareholding_research.summarize(report,today)
        quarter=quarterly_financials.summarize(report,today)
        annual=[x for k in ("REVENUE","NET_PROFIT","OPERATING_PROFIT","OPERATING_CASH_FLOW","TOTAL_ASSETS","TOTAL_LIABILITIES") if (x:=fiscal_item(report,k)) is not None]
        profile=q.obj(q.obj(q.obj(report.get("sections")).get("profile")).get("data"))
        sector=profile.get("sector") if isinstance(profile.get("sector"),str) and 0<len(profile["sector"])<=100 else None
        ratios=q.rows(q.obj(report.get("fundamental_quality")).get("sector_comparisons"))
        ownership=report["ownership_research"]
        # Do not convert undated provider P/E into point-in-time valuation.
        sol=[sector_test(report,"DEBT_EQUITY","LOWER"),sector_test(report,"INTEREST_COVERAGE","HIGHER")]
        val=[sector_test(report,"PE","LOWER"),sector_test(report,"PB","LOWER")]
        business=[]
        for metric,code in (("REVENUE","REVENUE_GROWTH_POSITIVE"),("NET_PROFIT","NET_PROFIT_GROWTH_POSITIVE")):
            row=q.annual(report,metric);v=row.get("change_percent")
            business.append(test(code,v if q.num(v) else None,q.num(v) and v>0,"REPORTED_CONSOLIDATED_ANNUAL",row.get("latest_period")))
        business.append(sector_test(report,"ROE","HIGHER"))
        own=[]
        for key in ("promoters","fii","other_dii","mutual_funds"):
            value=q._owner(report,key)
            own.append(test(key.upper()+"_NONDECLINING_REPORTED_SHARE",value,value is not None and value>=0,"REPORTED_COMPARABLE_QUARTERS",ownership.get("latest_period")))
        pledge=q.obj(company.get("independent_pledge_evidence"))
        enc=None
        try:
            v=pledge["total_encumbered_percent_of_promoter_shares"]
            p=date.fromisoformat(pledge["period"])
            if not ownership_conflict and pledge.get("isin")==isin and pledge.get("status")=="REPORTED_QUARTERLY_AGGREGATE" and 0<=(today-p).days<=150 and q.num(v) and 0<=v<=100 and re.fullmatch(r"[a-f0-9]{64}",pledge.get("source_sha256","")):enc=v
        except (ValueError,TypeError,KeyError):pass
        own.append(test("NO_REPORTED_PROMOTER_ENCUMBRANCE",enc,enc==0,"DATED_ISSUER_AGGREGATE",pledge.get("period") if enc is not None else None))
        # Source conflicts disable the associated score domains, not unrelated
        # price/ownership facts; retain separately labelled descriptive facts.
        def missing(cs):
            return [{**x,"status":"MISSING","observed":None,"basis":"CONFLICT_REVIEW_REQUIRED"} for x in cs]
        if financial_conflict:sol=missing(sol);val=missing(val);business=missing(business)
        if ownership_conflict:own=missing(own)
        for row in q.rows(company.get("observations")):
            if not isinstance(row,dict) or row.get("exchange") not in current or row.get("as_of")!=current[row["exchange"]] or type(row.get("id")) is not int or row["id"]<=0:continue
            if row.get("security_state") in ("PCA","SME","RELIST","IPO","SUSPENDED_REPORTED"):continue
            try:
                if not 1<=(today-date.fromisoformat(row["as_of"])).days<=4:continue
            except (ValueError,TypeError):continue
            horizon=row.get("horizon")
            if horizon not in ("SWING","SHORT_TERM","LONG_TERM","ELITE"):continue
            exact=[v for v in q.rows(factor.get("venue_technical_criteria")) if isinstance(v,dict) and v.get("id")==row["id"] and v.get("exchange")==row["exchange"] and v.get("as_of")==row["as_of"] and v.get("horizon")==horizon]
            tech=[test("POSITIVE_HORIZON_MOMENTUM",None,False,"CURRENT_ADJUSTED_TECHNICAL_REQUIRED"),test("ATR_AT_MOST_FIVE_PERCENT",None,False,"CURRENT_ADJUSTED_TECHNICAL_REQUIRED")]
            if len(exact)==1 and row.get("adjustment_status")=="ADJUSTED":
                for i,key in enumerate(("POSITIVE_HORIZON_MOMENTUM","ATR_AT_MOST_FIVE_PERCENT")):
                    x=q.one(exact[0].get("criteria"),"criterion",key);v=x.get("observed")
                    if q.num(v) and x.get("basis")=="DATED_ADJUSTED_TECHNICAL" and (i==0 or v>0):
                        tech[i]=test(key,v,v>0 if i==0 else v<=5,"DATED_ADJUSTED_TECHNICAL",row["as_of"])
            ds=[domain("SOLVENCY",sol),domain("VALUATION",val),domain("BUSINESS_QUALITY",business),domain("TECHNICAL",tech),domain("OWNERSHIP",own)]
            observed=round(sum(d["observed_weight"] for d in ds),4);earned=round(sum(d["earned_weight"] for d in ds),4)
            sensitivity=company.get("qsa_fiscal_cash_sensitivity") if not financial_conflict else None
            item={"isin":isin,"instrument_id":row["id"],"symbol":row.get("symbol"),"exchange":row["exchange"],"as_of":row["as_of"],"horizon":horizon,"sector":sector,
                  "price_basis":row.get("adjustment_status"),"close":row.get("close") if q.num(row.get("close")) and row["close"]>0 else None,
                  "status":"PARTIAL_RESEARCH_AVAILABLE" if observed else "CURRENT_OBSERVATION_ONLY","qualified":False,
                  "financial_conflict":financial_conflict,"ownership_conflict":ownership_conflict,"observed_weight":observed,"earned_weight":earned,"domains":ds,
                  "annual_metrics":annual,"quarterly":quarter,"reported_ratios":ratios,"ownership":ownership,"detail_rows":details(report,today),
                  "cash_sensitivity":sensitivity,"comparison_rank":None,"comparison_count":0}
            items.append(item)
            # No cross-sector, cross-date or different-coverage ranking.
            mask=tuple((x["criterion"],x["basis"],x.get("period")) for d in ds for x in d["criteria"] if x["status"]!="MISSING")
            if sector and observed>=40 and not financial_conflict and not ownership_conflict:
                cohorts[(row["exchange"],horizon,row["as_of"],sector,row.get("adjustment_status"),mask)].append(item)
    for group in cohorts.values():
        identities=Counter(row["isin"] for row in group)
        group=[row for row in group if identities[row["isin"]]==1]
        if len(group)<2:continue
        for row in group:
            row["comparison_count"]=len(group)
            row["comparison_rank"]=1+sum(x["earned_weight"]>row["earned_weight"] for x in group)
    daily=q.obj(q.obj(snapshot.get("strategy_validation")).get("daily_adjusted_history"))
    samples=[r for r in q.rows(daily.get("samples"))[:100] if isinstance(r,dict) and r.get("qualified") is False
             and r.get("exchange") in current and r.get("as_of")==current[r["exchange"]]] if daily.get("qualified") is False and daily.get("methodology")=="QSA-DAILY-ADJUSTED-OBSERVATIONS-1" else []
    return {**base,"status":"FUNCTIONAL_RESEARCH_AVAILABLE" if items or samples else "NO_CURRENT_RESEARCH","items":items,"daily_adjusted_samples":samples}
