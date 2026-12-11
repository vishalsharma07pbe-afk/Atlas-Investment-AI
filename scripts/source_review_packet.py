"""Unsigned public-market review material; never accepted as signed approval."""
import json,re,math,os
from pathlib import Path
from urllib.parse import urlsplit
from datetime import date
from hashlib import sha256
REVIEW_DIR=Path(__file__).resolve().parents[1]/"data/filing-reports"
GAP_CODES=frozenset(("RECONCILED_AUDITED_AND_QUARTERLY_CAPITAL_REQUIRED","CONFLICTING_REPORTED_PERIOD_CAPITAL","AUDITED_OWNER_PROFIT_CONFLICT",
    "COMPLETE_RECONCILED_ANNUAL_CASH_FLOW_REQUIRED","RECONCILED_AUDITED_INCOME_STATEMENT_REQUIRED",
    "DATED_ANNUAL_AND_INTERIM_BALANCES_REQUIRED","CURRENT_RAW_PRICE_REQUIRED",
    "CURRENT_DILUTED_SHARE_ACTION_AND_FINANCING_REVIEW_REQUIRED","PRICE_DATE_CASH_DEBT_MOVEMENT_REVIEW_REQUIRED",
    "AUDITED_EBIT_WORKING_CAPITAL_TAX_REVIEW_REQUIRED","INDEPENDENT_SCENARIO_ASSUMPTION_REVIEW_REQUIRED",
    "NATIVE_OR_INDEPENDENTLY_REVIEWED_ARCHIVE_BASIS_REQUIRED","INDEPENDENTLY_REVIEWED_ALTERNATE_PUBLISHER_BASIS_REQUIRED",
    "REVIEWED_COMMON_EQUITY_AND_REGULATORY_CAPITAL_REQUIRED","REVIEWED_COMMON_DIVIDENDS_REQUIRED","EXACT_SHARE_FILING_REQUIRED",
    "INDEPENDENTLY_REVIEWED_ALTERNATE_SHARE_BASIS_REQUIRED"))
FIELDS=("reported_share_checkpoints","reported_audited_capital","reported_quarterly_capital","reported_cash_debt_checkpoints","reported_annual_cash_inputs",
        "annual_fcfe_cash_flow_arithmetic_candidate_cr","reported_annual_income","reported_operating_candidates","raw_close",
    "annual_fcff_arithmetic_candidate","reported_parent_equity","reported_parent_dividends_cash_flow_cr")
def obj(v):return v if isinstance(v,dict) else {}
def digest(v):return isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) is not None
def public_url(v):
    if not isinstance(v,str) or len(v)>1000:return False
    try:u=urlsplit(v)
    except ValueError:return False
    return u.scheme=="https" and u.netloc in ("nsearchives.nseindia.com","nsearchives.nseindia.in","archives.nseindia.com",
        "www.nseindia.com","www.nseindia.in","www.bseindia.com","bseindia.com","www.ril.com","ril.com","www.tcs.com","tcs.com","www.infosys.com","infosys.com") and not u.query and not u.fragment
def iso(v):
    try:return isinstance(v,str) and date.fromisoformat(v).isoformat()==v
    except ValueError:return False
# Explicit public financial field allowlist. No generic traversal of unknown
# API response keys or free-text values into a console report.
NUMERIC_FIELDS=frozenset(("audited_weighted_diluted_shares","audited_fiscal_close_shares","audited_parent_options",
    "structured_parent_profit_cr","audited_parent_profit_cr",
    "quarterly_outstanding_shares","quarterly_full_conversion_shares","debt_cr","cash_cr","net_debt_cr",
    "capex_cr","net_borrowing_cr","operating_cash_cr","depreciation_cr","closing_cash_cr","cash_movement_cr",
    "revenue","other_income","total_income","expenses","profit_before_tax","total_tax","continuing_profit","net_profit",
    "finance_cost_cr","operating_ebit_arithmetic_candidate_cr","working_capital_cash_adjustment_cr",
    "working_capital_increase_arithmetic_candidate_cr","price_inr",
    "outstanding_shares","fully_paid_shares","partly_paid_shares","depositary_receipt_shares",
    "convertible_shares","warrant_shares","esop_shares","fully_diluted_shares",
    "reported_cash_change_cr","reported_debt_change_cr","reported_net_debt_change_cr","tail_days",
    "cash_flow_cr","historical_effective_tax_percent","parent_equity_cr","noncontrolling_equity_cr","total_equity_cr"))
DATE_FIELDS=frozenset(("date","period","audited_period","quarterly_period","reference_date"))
STATUS_VALUES=frozenset(("CONFLICTING_REPORTED_PERIOD_CAPITAL","DATED_REPORTED_CAPITAL_CHECKPOINTS",
    "RECONCILED_AUDITED_HISTORICAL_SHARE_NOTES","AUDITED_OWNER_PROFIT_CONFLICT",
    "RECONCILED_REPORTED_PERIOD_CHECKPOINTS","RECONCILED_ARCHIVE_PERIOD_CHECKPOINTS",
    "RESEARCH_ONLY_ARCHIVE_PERIOD_CHECKPOINTS","REPORTED_FULL_CONVERSION_CAPITAL","REPORTED_BORROWINGS_PLUS_LEASES",
    "PROVIDER_VALIDATED_RAW_CLOSE","OFFICIAL_NSE_FINAL_CLOSE","DESCRIPTIVE_SHARED_CASH_REPLAY",
    "Audited","Unaudited","INR_CRORE","POSITIVE_MAGNITUDE","NEGATIVE_CASH_FLOW","REPORTED_PARENT_EQUITY_NOT_COMMON_EQUITY"))
def numeric(v):
    return v if type(v) in (int,float) and abs(v)<=10**16 and math.isfinite(v) else None
def project(v):
    if type(v) in (int,float):return numeric(v)
    if not isinstance(v,dict):return None
    out={k:numeric(v[k]) for k in NUMERIC_FIELDS if k in v}
    out.update({k:v[k] for k in DATE_FIELDS if iso(v.get(k))})
    for k in ("status","audit_status","units","cash_sign_basis","balance_basis","basis"):
        value=v.get(k)
        if isinstance(value,str) and value in STATUS_VALUES:out[k]=value
    for k in ("source_sha256","source_url"):
        value=v.get(k)
        if (digest(value) if k=="source_sha256" else public_url(value)):out[k]=value
    hashes=v.get("source_hashes")
    if isinstance(hashes,list) and 1<=len(hashes)<=5 and all(digest(x) for x in hashes):out["source_hashes"]=hashes
    for k in ("fiscal_close","latest_interim"):
        child=v.get(k)
        if isinstance(child,dict):
            # Explicit two-level balance checkpoint projection; nested
            # arbitrary response objects never enter the review artifact.
            child_out={n:numeric(child[n]) for n in NUMERIC_FIELDS if n in child}
            child_out.update({n:child[n] for n in DATE_FIELDS if iso(child.get(n))})
            if digest(child.get("source_sha256")):child_out["source_sha256"]=child["source_sha256"]
            if public_url(child.get("source_url")):child_out["source_url"]=child["source_url"]
            if child.get("audit_status") in ("Audited","Unaudited"):child_out["audit_status"]=child["audit_status"]
            out[k]=child_out
    return out
def prepare(overview):
    result={"methodology":"UNSIGNED-PUBLIC-REVIEW-PACKET-1","runtime":"BLOCKED","status":"INDEPENDENT_REVIEW_REQUIRED",
            "qualified":False,"signed":False,"issuer_packets":[],"historical_review":{},
            "notice":"Unsigned review material only; not a valuation-basis or historical-review envelope. No independent approval is asserted."}
    if overview.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY" or overview.get("enabled") is not True:return result
    a=obj(overview.get("investment_analyst"))
    if a.get("methodology")!="INVESTMENT-ANALYST-1":return result
    result["runtime"]="PASS"
    stocks=a.get("stocks",[])
    if not isinstance(stocks,list):return result
    seen=set()
    for row in stocks[:100]:
        if not isinstance(row,dict):continue
        i=row.get("isin");p=obj(obj(row.get("automated_valuation")).get("source_bound_input_packet"))
        if not isinstance(i,str) or not re.fullmatch(r"INE[A-Z0-9]{9}",i) or i in seen or row.get("qualified") is not False:continue
        if p.get("status")!="OFFICIAL_ISSUER_INPUT_PACKET" or p.get("qualified") is not False or p.get("isin")!=i or not iso(p.get("annual_period")):continue
        sources=p.get("sources")
        if not isinstance(sources,list) or not 1<=len(sources)<=5 or any(not isinstance(s,dict) or not digest(s.get("sha256")) or not public_url(s.get("url")) or not iso(s.get("period")) or s.get("role") not in ("AUDITED_ANNUAL","AUDITED_CAPITAL","QUARTERLY_CAPITAL","INTERIM_BALANCE") for s in sources):continue
        if sum(s["role"]=="AUDITED_ANNUAL" and s["period"]==p["annual_period"] for s in sources)!=1:continue
        if len({s["role"] for s in sources})!=len(sources):continue
        gaps=p.get("missing_reviews")
        if not isinstance(gaps,list) or not gaps or any(not isinstance(g,str) or g not in GAP_CODES for g in gaps):continue
        financial_gaps=p.get("financial_sector_missing_reviews",[])
        if not isinstance(financial_gaps,list) or any(not isinstance(g,str) or g not in GAP_CODES for g in financial_gaps):continue
        packet={"isin":i,"annual_period":p["annual_period"],"sources":[{k:s[k] for k in ("role","period","sha256","url")} for s in sources],
                "reported_inputs":{k:project(p.get(k)) for k in FIELDS},"missing_reviews":list(dict.fromkeys(gaps+financial_gaps)),"qualified":False}
        # A review request cannot silently convert missing numeric evidence into zero.
        packet["packet_sha256"]=sha256(json.dumps(packet,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        result["issuer_packets"].append(packet);seen.add(i)
    history=obj(obj(a.get("multi_strategy")).get("historical_validation"))
    result["historical_review"]={"turtle_channel_experiments":project(history.get("turtle_channel_experiments")),
        "shared_cash_channel_replay":"DESCRIPTIVE_SHARED_CASH_REPLAY" if obj(history.get("shared_cash_channel_replay")).get("status")=="DESCRIPTIVE_SHARED_CASH_REPLAY" else None,
        "required":["POINT_IN_TIME_UNIVERSE_AND_DELISTING_REVIEW","CORPORATE_ACTION_AND_ADJUSTMENT_REVIEW",
                    "EXECUTION_COST_AND_LIQUIDITY_REVIEW","OUT_OF_SAMPLE_AND_LEAKAGE_REVIEW","INDEPENDENT_SIGNED_REVIEW_REQUIRED"]}
    return result


def export_local(overview,*,directory=REVIEW_DIR):
    """Write allowlisted public evidence only; the terminal receives counts."""
    packet=prepare(overview)
    summary={"runtime":"BLOCKED","status":"AWAITING_PUBLIC_REVIEW_EVIDENCE",
             "issuer_packet_count":len(packet["issuer_packets"]),"packet_written":False,"signed":False}
    if packet["runtime"]!="PASS" or not packet["issuer_packets"]:return summary
    try:
        # File is local and excluded from version control. No overwrites or
        # symlinks. A failed export must never be reported as a successful one.
        if directory.is_symlink() or not directory.is_dir():return {**summary,"status":"LOCAL_REVIEW_DIRECTORY_UNAVAILABLE"}
        fd=os.open(directory/"unsigned-public-review-packet.json",os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"w") as out:
            json.dump(packet,out,indent=2,allow_nan=False);out.write("\n")
    except FileExistsError:return {**summary,"status":"REVIEW_PACKET_ALREADY_EXISTS"}
    except (OSError,ValueError,TypeError):return {**summary,"status":"LOCAL_REVIEW_EXPORT_FAILED"}
    return {**summary,"runtime":"PASS","status":"UNSIGNED_LOCAL_REVIEW_PACKET_WRITTEN","packet_written":True}


# Fixed vocabulary concept hints, not semantic mappings or review approvals.
# Export only exact-ISIN receipt candidates from the existing authorized ledger.
XBRL_HINTS={
    "REVENUE":("RevenueFromOperations","RevenueFromOperationsNet"),
    "NET_PROFIT":("ProfitLoss","ProfitLossForPeriod"),
    "TOTAL_ASSETS":("Assets","TotalAssets"),
    "TOTAL_LIABILITIES":("Liabilities","TotalLiabilities"),
    "TOTAL_EQUITY":("Equity","TotalEquity"),
    "DILUTED_EPS":("DilutedEarningsLossPerShare","DilutedEarningsPerShare"),
    "BASIC_EPS":("BasicEarningsLossPerShare","BasicEarningsPerShare"),
    "OPERATING_CASH_FLOW":("NetCashFlowsFromUsedInOperatingActivities","CashFlowsFromUsedInOperatingActivities"),
    "WEIGHTED_AVERAGE_DILUTED_SHARES":("WeightedAverageNumberOfSharesOutstandingDiluted",),
}
def xbrl_hints(overview):
    if overview.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY" or overview.get("enabled") is not True:return []
    a=obj(overview.get("investment_analyst"));p=obj(a.get("trusted_publisher_recovery"))
    if p.get("status") not in ("RESEARCH_RECEIPTS_AVAILABLE","PARTIAL_RESEARCH_RECEIPTS_AVAILABLE","RESEARCH_ONLY"):return []
    receipts=p.get("receipts",[])
    if not isinstance(receipts,list):return []
    out=[];seen=set()
    for r in receipts[:30]:
        if not isinstance(r,dict) or r.get("qualified") is not False or r.get("status")!="DOCUMENT_RECEIPT_ONLY" or r.get("objective") not in ("ANNUAL_AUDITED","QUARTERLY_FILING") or r.get("publisher") not in ("NSE","BSE"):continue
        i=r.get("identity");h=r.get("sha256")
        if not isinstance(i,str) or not re.fullmatch(r"INE[A-Z0-9]{9}",i) or not digest(h) or h in seen or not public_url(r.get("url")):continue
        lead=obj(r.get("structured_filing_lead"))
        if lead.get("isin")!=i or lead.get("qualified") is not False:continue
        items=lead.get("concept_candidates",[])
        if not isinstance(items,list):continue
        choices=[]
        for row in items[:1200]:
            if not isinstance(row,dict):continue
            label=next((k for k,names in XBRL_HINTS.items() if row.get("concept") in names),None)
            unit="INR_PER_SHARE" if label in ("BASIC_EPS","DILUTED_EPS") else "SHARES" if label=="WEIGHTED_AVERAGE_DILUTED_SHARES" else "INR_CRORE"
            selector={k:row.get(k) for k in ("namespace","concept","context_id","unit_id")}
            if not label or row.get("unit_candidate")!=unit or not all(isinstance(x,str) and re.fullmatch(r"[A-Za-z0-9_.:/#-]{1,300}",x) for x in selector.values()):continue
            period=obj(row.get("period"))
            if not iso(period.get("end")) or (period.get("start") is not None and not iso(period["start"])) or type(period.get("dimensional_context")) is not bool:continue
            choices.append({"suggested_concept":label,"selector":selector,"unit":unit,"period":{k:period.get(k) for k in ("start","end","dimensional_context")}})
        if choices:
            seen.add(h);out.append({"isin":i,"source_sha256":h,"source_url":r["url"],"objective":r["objective"],"candidate_selectors":choices[:100],"signed":False,"qualified":False})
    return out

def event_review_hints(overview):
    """Unsigned exact public receipt/article crosswalk; no article prose or signatures."""
    if overview.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY" or overview.get("enabled") is not True:return []
    reports=obj(obj(overview.get("company_reports")).get("items"))
    allowed={"AUDITOR","GOING_CONCERN","RELATED_PARTY","REGULATORY","CAPITAL","PLEDGE","INSIDER","CORPORATE_EVENT"}
    result=[];seen=set()
    for isin,report in list(reports.items())[:100]:
        if not isinstance(isin,str) or not re.fullmatch(r"INE[A-Z0-9]{9}",isin) or obj(report).get("isin")!=isin or obj(report).get("qualified") is not False:continue
        review=obj(obj(obj(obj(report).get("finsight_research")).get("material_review")).get("independent_event_review"))
        items=review.get("review_candidates")
        if review.get("qualified") is not False or not isinstance(items,list):continue
        for c in items[:20]:
            if not isinstance(c,dict) or c.get("isin")!=isin or c.get("qualified") is not False or not digest(c.get("source_sha256")) or not digest(c.get("article_sha256")) or not public_url(c.get("source_url")):continue
            aid=c.get("article_id");topics=c.get("event_categories")
            if not isinstance(aid,str) or not re.fullmatch(r"[a-f0-9]{40}",aid) or not isinstance(topics,list) or not topics or any(not isinstance(t,str) or t not in allowed for t in topics) or not iso(c.get("earliest_review_date")):continue
            key=(isin,c["source_sha256"],aid,c["article_sha256"])
            if key in seen:continue
            seen.add(key)
            result.append({k:c[k] for k in ("isin","source_sha256","article_id","article_sha256","source_url","event_categories","earliest_review_date")}|{"signed":False,"qualified":False})
            if len(result)>=100:return result
    return result

def fund_mandate_hints(overview):
    """Prepare exact public scheme review targets; never construct a mandate."""
    if overview.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY" or overview.get("enabled") is not True:return []
    a=obj(overview.get("investment_analyst"));today=a.get("research_date")
    if a.get("methodology")!="INVESTMENT-ANALYST-1" or not iso(today):return []
    # Same fixed validators used by the engine; the CLI is also tested from
    # the intelligence package's standalone working directory.
    try:
        from intelligence.app import fund_mandates as m,fund_local_evidence as local
    except ModuleNotFoundError:
        from app import fund_mandates as m,fund_local_evidence as local
    today=date.fromisoformat(today)
    groups=a.get("funds")
    if not isinstance(groups,list):return []
    out=[];seen=set()
    for group in groups[:20]:
        category=obj(group).get("category")
        if category not in ("LARGE_CAP","MID_CAP","SMALL_CAP"):continue
        items=obj(group).get("items")
        if not isinstance(items,list):continue
        for row in items[:10]:
            if not isinstance(row,dict) or row.get("qualified") is not False:continue
            code=row.get("identifier");isin=row.get("isin_growth");nav_date=row.get("nav_date")
            if (not isinstance(code,str) or not re.fullmatch(r"[1-9][0-9]{5,8}",code)
                    or not isinstance(isin,str) or not re.fullmatch(r"INF[A-Z0-9]{9}",isin)
                    or not iso(nav_date) or not 0<=(today-date.fromisoformat(nav_date)).days<=7):continue
            context=obj(row.get("fund_evidence"));benchmark=obj(context.get("benchmark_context"))
            if benchmark.get("basis")==m.BASIS and m.valid_context(benchmark,code,nav_date,isin):continue
            if (code,isin) in seen:continue
            seen.add((code,isin))
            notices=[]
            values=context.get("reported_mandate_changes")
            for v in values[:32] if isinstance(values,list) else []:
                if (not m._valid_observation(v,today) or v.get("scheme_code")!=code
                        or v.get("isin_growth")!=isin):continue
                notices.append({k:v[k] for k in ("published_on","effective_on","old_benchmark",
                                                "new_benchmark","source_url","source_sha256")})
            anchors=None
            first=benchmark.get("tri_from_close")
            if (iso(first) and benchmark.get("tri_through_close")==nav_date
                    and 1050<=(date.fromisoformat(nav_date)-date.fromisoformat(first)).days<=1120
                    and benchmark.get("benchmark") in local.INDEXES
                    and digest(benchmark.get("tri_marks_sha256"))):
                anchors={"from_close":first,"through_close":nav_date,
                    "comparison_only_benchmark":benchmark["benchmark"],
                    "tri_marks_sha256":benchmark["tri_marks_sha256"]}
            out.append({"scheme_code":code,"isin_growth":isin,"category":category,
                "nav_date":nav_date,"comparison_anchors":anchors,"observed_notice_candidates":notices,
                "required":["ORIGINAL_MANDATE_AND_COMPLETE_NOTICE_HISTORY_REQUIRED",
                            "EXACT_TRANSITION_CLOSE_AND_GROSS_TRI_REQUIRED"],
                "signed":False,"qualified":False})
    return out[:30]


QSA_REVIEW_CRITERIA=frozenset(("CURRENT_SECTOR_AND_ISSUER_REVIEW_REQUIRED","REVIEWED_PE_AT_OR_BELOW_OWN_HISTORICAL_MEDIAN",
    "REVENUE_GROWTH_POSITIVE","NET_PROFIT_POSITIVE","NET_PROFIT_GROWTH_POSITIVE","CASH_AT_LEAST_REPORTED_PROFIT",
    "PROMOTERS_NONDECLINING_REPORTED_SHARE","FII_NONDECLINING_REPORTED_SHARE","OTHER_DII_NONDECLINING_REPORTED_SHARE",
    "MUTUAL_FUNDS_NONDECLINING_REPORTED_SHARE","NO_REPORTED_PROMOTER_ENCUMBRANCE","REPORTED_TOTAL_EQUITY_POSITIVE",
    "DEBT_TO_EQUITY_AT_MOST_ONE","OPERATING_CASH_POSITIVE","PARENT_PROFIT_POSITIVE",
    "REPORTED_PROFIT_TO_CLOSING_PARENT_EQUITY_POSITIVE","REPORTED_PROFIT_GROWTH_POSITIVE","CET1_PERCENT",
    "TOTAL_CAPITAL_RATIO_PERCENT","NET_NPA_PERCENT","CAPITAL_ADEQUACY_PERCENT","SOLVENCY_RATIO"))


def qsa_rows(value):
    return [r for r in value if isinstance(r,dict)] if isinstance(value,list) else []


def qsa_review_hints(overview):
    """Prepare a local unsigned exact-issuer sector/history review request."""
    if overview.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY" or overview.get("enabled") is not True:return []
    a=obj(overview.get("investment_analyst"));today=a.get("research_date")
    if a.get("methodology")!="INVESTMENT-ANALYST-1" or not iso(today):return []
    out=[]
    for i,r in list(obj(obj(overview.get("company_reports")).get("items")).items())[:100]:
        if not isinstance(i,str) or not re.fullmatch(r"INE[A-Z0-9]{9}",i) or obj(r).get("isin")!=i or r.get("qualified") is not False:continue
        q=obj(r.get("quantitative_factor_review"));rec=obj(q.get("financial_reconciliation"))
        if rec.get("status") not in ("COMPARISON_AVAILABLE","ISSUER_REPORTED_ONLY") or rec.get("qualified") is not False or not iso(rec.get("period")) or not digest(rec.get("issuer_source_sha256")):continue
        sources=[s for s in qsa_rows(rec.get("sources")) if isinstance(s,dict) and s.get("sha256")==rec["issuer_source_sha256"] and s.get("period")==rec["period"] and public_url(s.get("url"))]
        if len(sources)!=1:continue
        listings={}
        for score in qsa_rows(q.get("listing_scores")):
            if not isinstance(score,dict) or score.get("qualified") is not False or score.get("exchange") not in ("NSE","BSE") or not iso(score.get("as_of")) or not 1<=(date.fromisoformat(today)-date.fromisoformat(score["as_of"])).days<=5:continue
            missing={x["criterion"] for domain in qsa_rows(score.get("domains")) if isinstance(domain,dict)
                for x in qsa_rows(domain.get("criteria")) if isinstance(x,dict) and x.get("status")=="MISSING" and isinstance(x.get("criterion"),str) and x["criterion"] in QSA_REVIEW_CRITERIA}
            if not missing:continue
            key=(score["exchange"],score["as_of"]);listings.setdefault(key,set()).update(missing)
        if not listings:continue
        facts=obj(rec.get("issuer_facts"))
        out.append({"isin":i,"annual_period":rec["period"],"annual_source":{"url":sources[0]["url"],"sha256":rec["issuer_source_sha256"]},
            "issuer_facts":{k:numeric(facts[k]) for k in ("REVENUE","NET_PROFIT","OWNERS_PROFIT","OPERATING_CASH_FLOW","TOTAL_EQUITY","PARENT_EQUITY","BORROWINGS_PLUS_LEASES","CASH_EQUIVALENTS") if k in facts and numeric(facts[k]) is not None},
            "listings":[{"exchange":v,"as_of":d,"missing_criteria":sorted(m)} for (v,d),m in sorted(listings.items())],
            "required_reviews":["DATED_SECTOR_AND_ISSUER_REVIEW","SAME_SHARE_BASIS_POINT_IN_TIME_DILUTED_TTM_EPS_AND_MONTHLY_PRICES","EXACT_CURRENT_DAILY_PRICE_AND_EPS_ANCHOR_IF_NEEDED"],
            "signed":False,"qualified":False})
    return out


def prepare_generated(overview,*,directory=REVIEW_DIR):
    """One command prepares an immutable, unsigned, content-addressed local packet.
    No automatic signing, grants, active manifest changes or overwrite of a reviewer file.
    """
    packet=prepare(overview)
    hints=xbrl_hints(overview);events=event_review_hints(overview);mandates=fund_mandate_hints(overview);qsa=qsa_review_hints(overview)
    result={"status":"AWAITING_REVIEWABLE_EVIDENCE","issuer_packets":len(packet["issuer_packets"]),"xbrl_receipts":len(hints),"event_review_candidates":len(events),"fund_mandate_review_targets":len(mandates),"qsa_review_targets":len(qsa),"signed":False}
    if packet["runtime"]!="PASS" or not (packet["issuer_packets"] or hints or events or mandates or qsa):return result
    packet["qsa_review_hints"]=qsa
    packet["xbrl_mapping_hints"]=hints
    packet["event_review_hints"]=events
    packet["fund_mandate_review_hints"]=mandates
    raw=(json.dumps(packet,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
    if len(raw)>2_000_000:return {**result,"status":"REVIEW_PACKET_SIZE_LIMIT"}
    name="unsigned-source-preparation-"+sha256(raw).hexdigest()+".json"
    try:
        if directory.is_symlink() or not directory.is_dir():return {**result,"status":"LOCAL_REVIEW_DIRECTORY_UNAVAILABLE"}
        fd=os.open(directory/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        try:
            with os.fdopen(fd,"wb") as out:out.write(raw)
        except OSError:
            (directory/name).unlink(missing_ok=True);raise
    except FileExistsError:
        try:
            fd=os.open(directory/name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            with os.fdopen(fd,"rb") as existing:
                if existing.read(len(raw)+1)==raw:return {**result,"status":"UNSIGNED_PACKET_ALREADY_PREPARED"}
        except OSError:pass
        return {**result,"status":"LOCAL_REVIEW_EXPORT_FAILED"}
    except (OSError,ValueError,TypeError):return {**result,"status":"LOCAL_REVIEW_EXPORT_FAILED"}
    return {**result,"status":"UNSIGNED_PACKET_PREPARED"}
