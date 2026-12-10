"""One bounded public company report per exact ISIN. No private data or provider requests."""
from collections import defaultdict
from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
from .replay_evidence import exact_isin
from . import company_venues

HORIZONS=("SWING","SHORT_TERM","LONG_TERM")
NOTICE="Shared reported company evidence and exact dated venue/horizon observations. No transfer of price levels, replay or execution clearance between venues. Current sampled research only; not a full registry or a qualified recommendation."

def entries(snapshot):
    if not snapshot.get("enabled") or snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY":return
    try:today=date.fromisoformat(snapshot["research_date"])
    except (ValueError,TypeError,KeyError):return
    def valid(row):
        if not isinstance(row,dict) or not exact_isin(row.get("isin")) or row.get("exchange") not in ("NSE","BSE") or type(row.get("id")) is not int or row["id"]<=0:return False
        try:return 1<=(today-date.fromisoformat(row["as_of"])).days<=4
        except (ValueError,TypeError,KeyError):return False
    current_venues={}
    for section in snapshot.get("sections",[]):
        if section.get("section") not in ("NSE","BSE") or section.get("status")!="READY":continue
        result=section.get("result") or {}
        coverage=result.get("discovery_coverage") or {}
        if coverage.get("calendar_checked_on")!=today.isoformat() or coverage.get("calendar_status")!="PUBLISHED_SESSION":continue
        current_venues[section["section"]]=coverage.get("expected_session")
        for horizon in HORIZONS:
            group=(result.get("horizons") or {}).get(horizon) or {}
            if group.get("status")!="TECHNICAL_WATCH_ONLY":continue
            for row in group.get("candidates",[])[:5]:
                if valid(row) and row["exchange"]==section["section"] and row["as_of"]==coverage.get("expected_session"):yield horizon,row
    screen=snapshot.get("steady_momentum") or {}
    lists=[(screen.get("strict_suggestions") or {}).get("items",[]),(screen.get("reported_suggestions") or {}).get("items",[]),screen.get("items",[])]+[screen.get("category_items",{}).get(k,[]) for k in ("LARGE_CAP","MID_CAP","SMALL_CAP")]
    for rows in lists:
        for row in rows[:10]:
            if valid(row) and row.get("status")=="SCREEN_MATCH_ONLY" and row["as_of"]==current_venues.get(row["exchange"]):yield "ELITE",row

def grouped(snapshot):
    groups=defaultdict(list)
    for horizon,row in entries(snapshot):groups[row["isin"]].append((horizon,row))
    return groups

def attach(snapshot,instant):
    reports={}
    venues=company_venues.collect(snapshot,instant)
    from . import publisher_integration, qsa_financial_reconciliation as qsa, valuation_multiple_experiment, qsa_xbrl_annual, qsa_xbrl_statement, finsight_research, shareholding_research, official_announcement_leads
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    alternate=publisher_integration.ledger(instant)
    for isin,items in grouped(snapshot).items():
        observations={}
        conflict=False
        company=[]
        reviews=[]
        news=[]
        pledges=[]
        financial=[]
        annuals=[]
        comparative={}
        official={}
        brackets={}
        findings=set()
        deal_venues=set()
        for horizon,row in items:
            if (row.get("deal_evidence") or {}).get("status")=="LOCAL_REPORTED_ONLY":deal_venues.add(row["exchange"])
            findings.update(v for v in (row.get("governance_review") or {}).get("findings",[]) if isinstance(v,str))
            key=(horizon,row["exchange"],row["id"],row["as_of"])
            ref={k:row.get(k) for k in ("id","symbol","exchange","as_of","close","adjustment_status","history_count","security_state")}
            ref["horizon"]=horizon
            ref["qualification_status"]=(row.get("stock_qualification") or {}).get("status",row.get("status","WATCH_ONLY"))
            if key in observations and observations[key]!=ref:conflict=True
            observations[key]=ref
            for block in ("stock_qualification","selection_company_context","company_venue_context"):
                findings.update(v for v in (row.get(block) or {}).get("review_findings",[]) if isinstance(v,str))
            evidence=row.get("company_evidence") or {}
            try:
                captured=datetime.fromisoformat(evidence["retrieved_at"])
                if evidence.get("isin")==isin and captured.tzinfo and instant-timedelta(hours=24)<=captured<=instant:
                    company.append(evidence)
            except (TypeError,ValueError,KeyError):pass
            pledge=row.get("independent_pledge_evidence") or {}
            if pledge.get("isin")==isin and pledge.get("status")=="REPORTED_QUARTERLY_AGGREGATE":
                pledges.append(pledge)
                if pledge.get("total_encumbered_shares",0)>0:findings.add("ISSUER_REPORTED_PROMOTER_ENCUMBRANCE_REVIEW")
            relative=row.get("sector_price_context") or {}
            if relative.get("isin")==isin and relative.get("exchange")==row["exchange"] and relative.get("id")==row["id"] and relative.get("as_of")==row["as_of"]:
                k=(row["exchange"],row["id"],row["as_of"])
                if k in comparative and comparative[k]!=relative:
                    findings.add("CONFLICTING_SECTOR_PRICE_EVIDENCE")
                    comparative[k]=None
                elif k not in comparative:comparative[k]=relative
            index=row.get("official_sector_benchmark") or {}
            if index.get("isin")==isin and index.get("exchange")==row["exchange"] and index.get("id")==row["id"] and index.get("as_of")==row["as_of"]:
                key=(row["exchange"],row["id"],row["as_of"])
                if key in official and official[key]!=index:
                    findings.add("CONFLICTING_OFFICIAL_SECTOR_BENCHMARK")
                    official[key]=None
                elif key not in official:official[key]=index
            bracket=row.get("bracket_research") or {}
            expected_horizon="SWING" if horizon=="ELITE" else horizon
            if (bracket.get("methodology")=="BRACKET-SCENARIO-1" and bracket.get("status")=="STRICT_HISTORICAL_BRACKET"
                    and bracket.get("calendar_status")=="STORED_SESSIONS_MATCHED" and bracket.get("adjustment_status")=="ADJUSTED"
                    and row.get("adjustment_status")=="ADJUSTED" and bracket.get("as_of")==row["as_of"] and bracket.get("horizon")==expected_horizon):
                k=(expected_horizon,row["exchange"],row["id"],row["as_of"])
                value={"exchange":row["exchange"],"id":row["id"],"isin":isin,**{field:bracket.get(field) for field in
                    ("horizon","as_of","first_date","reference_close","lower_reference","upper_reference","stress_gap_percent","entry_cases","notice","history_fingerprint")}}
                if k in brackets and brackets[k]!=value:
                    findings.add("CONFLICTING_BRACKET_EVIDENCE")
                    brackets[k]=None
                elif k not in brackets:brackets[k]=value
            annual=row.get("independent_annual_financial_evidence") or {}
            if annual.get("isin")==isin:annuals.append(annual)
            partial=row.get("partial_annual_income_evidence") or {}
            if partial.get("isin")==isin and partial.get("status")=="REPORTED_AUDITED_INCOME_ONLY":annuals.append(partial)
            filing=row.get("independent_financial_evidence") or {}
            if filing.get("isin")==isin and filing.get("status")=="REPORTED_CONSOLIDATED_FILING":
                financial.append(filing)
                findings.update((row.get("governance_review") or {}).get("findings",[]))
            headline=row.get("news_evidence") or {}
            if headline.get("isin")==isin and headline.get("source_instrument_key")=="NSE_EQ|"+isin:
                try:
                    captured=datetime.fromisoformat(headline["retrieved_at"])
                    if captured.tzinfo and instant-timedelta(hours=2)<=captured<=instant:news.append(headline)
                except (TypeError,ValueError,KeyError):pass
            review=row.get("ai_review") or {}
            if review.get("company_isin")==isin:reviews.append(review)
        # Same capture must carry the same source sections. Prefer the enriched
        # representation (peer context) without mixing different captures.
        shared=None
        if company:
            latest=max(datetime.fromisoformat(r["retrieved_at"]) for r in company)
            current=[r for r in company if datetime.fromisoformat(r["retrieved_at"])==latest]
            if all(r.get("sections")==current[0].get("sections") for r in current):
                shared=max(current,key=lambda r:len(r))
            else:findings.add("CONFLICTING_COMPANY_SOURCE_CAPTURE")
        review=reviews[0] if reviews and all(r==reviews[0] for r in reviews) else None
        if conflict:
            findings.add("CONFLICTING_LISTING_OBSERVATIONS")
            continue
        other=venues.get(isin,[])
        findings.update("REPORTED_"+r["security_state"]+"_AT_"+r["exchange"] for r in other if r.get("security_state") in company_venues.SPECIAL)
        findings.update(f for r in other for f in (r.get("exchange_surveillance") or {}).get("findings",[]))
        shared_news=news[0] if news and all(r==news[0] for r in news) else None
        if news and shared_news is None:findings.add("CONFLICTING_COMPANY_NEWS_CAPTURE")
        shared_pledge=pledges[0] if pledges and all(p==pledges[0] for p in pledges) else None
        if pledges and shared_pledge is None:findings.add("CONFLICTING_PLEDGE_FILING_EVIDENCE")
        # The alternate publisher ledger already enforces current exact scope,
        # source rights and receipt freshness. Do not retry denied native URLs
        # or infer masked fields from declarations or provider percentages.
        if "CONFLICTING_PLEDGE_FILING_EVIDENCE" not in findings:
            candidates=publisher_integration.select(alternate,isin,"SHARE_CAPITAL",instant)
            alternate_pledge,pledge_conflict=publisher_integration.latest_pledge(candidates,isin,today,native=shared_pledge)
            if pledge_conflict:
                findings.add("CONFLICTING_PLEDGE_FILING_EVIDENCE")
                shared_pledge=None
            elif alternate_pledge is not None:
                shared_pledge=alternate_pledge
                if shared_pledge["total_encumbered_shares"]>0:findings.add("ISSUER_REPORTED_PROMOTER_ENCUMBRANCE_REVIEW")
        # Cross-source comparison can differ by view availability; reconcile
        # the source capture independently of supplementary provider context.
        source=[{k:v for k,v in r.items() if k!="comparison"} for r in financial]
        shared_financial=None
        if source and all(r==source[0] for r in source):
            shared_financial={**source[0]}
            from .nse_financial_filings import compare
            shared_financial["comparison"]=compare(shared_financial,shared)
        elif source:findings.add("CONFLICTING_FINANCIAL_FILING_EVIDENCE")
        from . import quant_stock_review
        # Company identity is known from the current listing registry even
        # when provider financials are unavailable. Preserve independent venue
        # evidence and the actual originating horizon without synthesizing facts.
        factor_rows=[{**row,"review_horizon":horizon} for horizon,row in items]
        factor_review=quant_stock_review.summarize(shared or {"isin":isin},shared_pledge,factor_rows,today)
        try:
            structured=[];quarterly=[]
            receipts=publisher_integration.select(alternate,isin,"ANNUAL_AUDITED",instant,allow_receipt_only=True)+publisher_integration.select(alternate,isin,"QUARTERLY_FILING",instant,allow_receipt_only=True)
            for receipt in receipts:
                typed=publisher_integration.statement(receipt,today)
                if typed:
                    (annuals if receipt["objective"]=="ANNUAL_AUDITED" else quarterly).append(typed)
                elif receipt.get("structured_filing_lead"):
                    normalized=qsa_xbrl_statement.read(receipt,today) or qsa_xbrl_annual.read(receipt,today)
                    if normalized:structured.append(normalized)
            factor_review["quarterly_reconciliation"]=qsa_xbrl_statement.quarterly(structured,[*financial,*quarterly])
            reconciled=qsa.reconcile(shared or {},annuals,isin,today,structured=structured)
            factor_review["financial_reconciliation"]=reconciled
            conflicts=qsa.conflict_codes(reconciled,factor_review["quarterly_reconciliation"],
                native_conflict="CONFLICTING_FINANCIAL_FILING_EVIDENCE" in findings)
            factor_review["financial_review_conflicts"]=conflicts
            findings.update(conflicts)
            factor_review["listing_scores"]=qsa.complete(factor_review,reconciled,shared or {"isin":isin},[row for _,row in items],today,qsa.sector_review(isin,today),valuation_multiple_experiment.read)
        except (ValueError,TypeError,KeyError,AttributeError,OSError,ArithmeticError):
            factor_review.setdefault("financial_reconciliation",{"status":"RECONCILIATION_UNAVAILABLE","qualified":False})
            factor_review["listing_scores"]=[]
        # Independent aggregate fiscal cash sensitivity, not dependent on
        # price-date shares, signed assumptions or the strict valuation lane.
        from . import qsa_functional
        fiscal_sensitivity=None
        if not factor_review.get("financial_review_conflicts") and "CONFLICTING_COMPANY_SOURCE_CAPTURE" not in findings:
            try:
                fiscal_sensitivity=qsa_functional.cash_sensitivity(annuals,factor_review.get("financial_reconciliation") or {},isin,instant)
            except (ValueError,TypeError,KeyError,AttributeError,OSError,ArithmeticError):
                pass
        ownership=shareholding_research.summarize(shared,today) if shared else {}
        intelligence=finsight_research.company_context(isin,findings,shared_news,ownership,review,deal_venues)
        intelligence["official_announcement_leads"]=official_announcement_leads.current(alternate,isin,instant)
        from . import finsight_disclosures
        intelligence["official_disclosures"]=finsight_disclosures.current(alternate,isin,instant)
        from . import finsight_material_review
        intelligence["material_review"]=finsight_material_review.assess(isin,intelligence["official_announcement_leads"],intelligence["official_disclosures"],shared_news,instant)
        reports[isin]={"qsa_fiscal_cash_sensitivity":fiscal_sensitivity,"finsight_research":intelligence,"quantitative_factor_review":factor_review,"isin":isin,"status":"REVIEW_REQUIRED" if findings else "RESEARCH_ONLY",
            "observations":[observations[k] for k in sorted(observations)],
            "observed_venues":sorted({r["exchange"] for r in observations.values()}|{r["exchange"] for r in other}),
            "venue_observations":[{**r,"quote":company_venues.fresh_quote(r,instant)} for r in sorted(other,key=lambda r:(r["exchange"],r["id"]))],
            "review_findings":sorted(findings),"company_evidence":shared,"news_evidence":shared_news,"independent_pledge_evidence":shared_pledge,"independent_financial_evidence":shared_financial,"sector_price_context":[comparative[k] for k in sorted(comparative) if comparative[k] is not None],"official_sector_benchmarks":[official[k] for k in sorted(official) if official[k] is not None],"ai_review":review,"bracket_research":[brackets[k] for k in sorted(brackets) if brackets[k] is not None],
            "qualified":False,"notice":NOTICE}
    snapshot["company_reports"]={"status":"AVAILABLE" if reports else "AWAITING_EVIDENCE","items":reports,"notice":NOTICE}
    return snapshot
