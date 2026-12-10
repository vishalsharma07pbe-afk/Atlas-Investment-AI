"""Same-period source reconciliation and a complete conditional factor score.

Source-only observations remain distinct. These weights and thresholds are
research heuristics, not validated selection policy or probabilities.
"""
from datetime import date,timedelta
from pathlib import Path
from math import isfinite
import json,re
from . import quant_stock_review as q, publisher_integration as pub
from . import nse_financial_filings as filings
from .independent_valuation import bounded_read
from .reviewed_valuation_assumptions import verify_envelope,_unique

VERSION="QSA-SOURCE-RECONCILIATION-1"
BAD_AUDIT_OPINIONS={"QUALIFIED_OPINION","ADVERSE_OPINION","DISCLAIMER_OF_OPINION","ISSUER_REPORTED_AUDIT_QUALIFICATION"}
NOTICE="Issuer and provider observations are separately attributed. Same-period arithmetic agreement is not audit or source certification; incompatible definitions are not combined."
def valid_annual(value,isin,today):
    try:
        if value.get("isin")!=isin or value.get("qualified") is not False or value.get("scope")!="CONSOLIDATED" or value.get("units")!="INR_CRORE" or value.get("year_to_date_audit_status")!="Audited" or not re.fullmatch(r"[a-f0-9]{64}",value.get("source_sha256","")):return False
        period=date.fromisoformat(value["period"])
        if value.get("acquisition_method")==pub.VERSION:return pub.valid_annual(value,today)
        if value.get("status")=="REPORTED_AUDITED_INCOME_ONLY":
            return (value.get("cash_flow_valuation_eligible") is False and filings.annual_income_valid(value,isin,period,value["source_url"],today))
        return filings.annual_document_valid(value,isin,period,value["source_url"],today)
    except (TypeError,ValueError,KeyError,AttributeError):return False

def facts(annual):
    income=q.obj(annual.get("year_to_date"));cash=q.obj(annual.get("cash_flow_ytd"));balance=q.obj(annual.get("annual_balance_sheet"));parent=q.obj(annual.get("reported_parent_equity"))
    result={k:income.get(v) for k,v in (("REVENUE","revenue"),("TOTAL_INCOME","total_income"),("NET_PROFIT","net_profit"),("OWNERS_PROFIT","owners_profit"))}
    if annual.get("status")=="REPORTED_AUDITED_INCOME_ONLY":return {k:v for k,v in result.items() if q.num(v)}
    if cash.get("period_basis")=="FULL_FISCAL_YEAR":result["OPERATING_CASH_FLOW"]=cash.get("operating_cash_flow_cr")
    if balance.get("basis")=="REPORTED_BORROWINGS_PLUS_LEASES" and balance.get("period")==annual.get("period"):
        result.update({k:balance.get(v) for k,v in (("TOTAL_ASSETS","total_assets_cr"),("TOTAL_LIABILITIES","total_liabilities_cr"),("TOTAL_EQUITY","total_equity_cr"),("BORROWINGS_PLUS_LEASES","borrowings_plus_leases_cr"),("CASH_EQUIVALENTS","cash_equivalents_cr"))})
    if parent.get("basis")=="REPORTED_PARENT_EQUITY_NOT_COMMON_EQUITY" and parent.get("period")==annual.get("period") and parent.get("audit_status")=="Audited":
        result["PARENT_EQUITY"]=parent.get("parent_equity_cr")
    return {k:v for k,v in result.items() if q.num(v)}

def reconcile(report,annuals,isin,today,*,structured=()):
    result={"methodology":VERSION,"status":"NO_CURRENT_ISSUER_ANNUAL","qualified":False,"comparisons":[],"issuer_facts":{},"sources":[],"notice":NOTICE}
    values=[{**r,"facts":facts(r)} for r in annuals if isinstance(r,dict) and valid_annual(r,isin,today)]
    # Structured inputs come only from the scoped receipt + signed review reader.
    values.extend(r for r in structured if r.get("isin")==isin and r.get("qualified") is False and (r.get("methodology")=="ATLAS-QSA-XBRL-ANNUAL-1" or r.get("methodology")=="ATLAS-QSA-XBRL-STATEMENT-2" and r.get("period_basis")=="ANNUAL"))
    if not values:return result
    period=max(r["period"] for r in values);values=[r for r in values if r["period"]==period]
    known={}
    conflicts=set()
    # Compare every same-period observation before choosing the most complete
    # whole source. A duplicate representation must not conceal a discrepancy
    # in a field absent from the representation ultimately selected.
    ranges={}
    for row in values:
        h=row["source_sha256"];prev=known.get(h)
        if prev is None or len(row["facts"])>len(prev["facts"]):known[h]=row
        for k,v in row["facts"].items():
            unit=q.obj(row.get("units")).get(k,"SHARES" if k.endswith("_SHARES") else "INR_PER_SHARE" if k.endswith("_EPS") else "INR_CRORE")
            low,high,units,by_hash=ranges.setdefault(k,[v,v,set(),{}])
            ranges[k][:2]=min(low,v),max(high,v)
            units.add(unit)
            if h in by_hash and abs(by_hash[h]-v)>.000001:conflicts.add(k)
            by_hash.setdefault(h,v)
    for k,(low,high,units,_) in ranges.items():
        tolerance=0 if k.endswith("_SHARES") else .000001 if k.endswith("_EPS") else .020001
        if len(units)!=1 or high-low>tolerance:conflicts.add(k)
    opinions=sorted({r["audit_opinion"] for r in values if r.get("audit_opinion") in BAD_AUDIT_OPINIONS|{"UNMODIFIED_OPINION"}})
    if len(opinions)>1:conflicts.add("AUDIT_OPINION")
    result.update(period=period,observed_audit_opinions=opinions,
                  sources=[{"sha256":r["source_sha256"],"url":r["source_url"],"period":period} for r in known.values()])
    if conflicts:return {**result,"status":"ISSUER_SOURCE_CONFLICT","conflicting_metrics":sorted(set(conflicts))}
    # Select a whole source, never splice different audited documents.
    chosen=max(known.values(),key=lambda r:(len(r["facts"]),r["source_sha256"]));data=chosen["facts"]
    if not data:return {**result,"status":"NO_TYPED_ISSUER_FACTS"}
    result.update(issuer_facts=data,issuer_source_sha256=chosen["source_sha256"],issuer_units={k:q.obj(chosen.get("units")).get(k,"INR_CRORE") for k in data},status="ISSUER_REPORTED_ONLY",audit_opinion=chosen.get("audit_opinion"),
                  issuer_fact_basis="AUDITED_INCOME_ONLY" if chosen.get("status")=="REPORTED_AUDITED_INCOME_ONLY" else "SOURCE_REPORTED_STATEMENT")
    for metric,aliases in (("REVENUE",("REVENUE","TOTAL_INCOME")),("NET_PROFIT",("NET_PROFIT","OWNERS_PROFIT")),("OPERATING_CASH_FLOW",("OPERATING_CASH_FLOW",)),("TOTAL_ASSETS",("TOTAL_ASSETS",))):
        r=q.annual(report,metric);refs=[(k,data[k]) for k in aliases if k in data]
        if not refs or not r or r.get("latest_period")!=period[:7]:continue
        v=r["latest_value"];options=[]
        for key,actual in refs:
            diff=v-actual;tolerance=max(.1,abs(actual)*.01)
            options.append({"concept":key,"issuer_value_cr":actual,"difference_cr":round(diff,6),"within_tolerance":abs(diff)<=tolerance})
        matches=[x["concept"] for x in options if x["within_tolerance"]]
        result["comparisons"].append({"metric":metric,"provider_value_cr":v,"provider_source":r.get("source"),"references":options,"status":"ARITHMETIC_MATCH_NOT_SCOPE_PROOF" if matches else "DIFFERENCE_REVIEW","matching_concepts":matches})
    if result["comparisons"]:
        result["status"]="PROVIDER_DIFFERENCE_REVIEW" if any(x["status"]=="DIFFERENCE_REVIEW" for x in result["comparisons"]) else "COMPARISON_AVAILABLE"
    return result

def sector_review(isin,today,directory=Path("/app/filing-reports")):
    """Sector thresholds are explicit signed inputs, not guessed from names."""
    try:
        if not q.exact_isin(isin):return None
        body=verify_envelope(json.loads(bounded_read(directory/f"qsa-sector-{isin}.json",24000),object_pairs_hook=_unique),directory/"valuation-review-public-key.bin")
        if not isinstance(body,dict) or set(body)!={"schema","isin","sector","reviewed_on","expires_on","period","annual_source_sha256","regulatory_criteria"} or body["schema"]!="ATLAS-QSA-SECTOR-1" or body["isin"]!=isin:return None
        reviewed,expires=date.fromisoformat(body["reviewed_on"]),date.fromisoformat(body["expires_on"])
        if not reviewed<=today<=expires<=reviewed+timedelta(days=90) or not re.fullmatch(r"[a-f0-9]{64}",body["annual_source_sha256"]):return None
        keys={"NON_FINANCIAL":set(),"BANK":{"CET1_PERCENT","TOTAL_CAPITAL_RATIO_PERCENT","NET_NPA_PERCENT"},"NBFC":{"CAPITAL_ADEQUACY_PERCENT","NET_NPA_PERCENT"},"INSURANCE":{"SOLVENCY_RATIO"}}
        expected=keys.get(body["sector"]);criteria=body["regulatory_criteria"]
        if expected is None or not isinstance(criteria,dict) or set(criteria)!=expected:return None
        for k,item in criteria.items():
            if not isinstance(item,dict) or set(item)!={"observed","reviewed_threshold","direction","source_sha256"} or not all(q.num(item[x]) and 0<=item[x]<=1000 for x in ("observed","reviewed_threshold")) or item["direction"]!=("AT_MOST" if k=="NET_NPA_PERCENT" else "AT_LEAST") or not re.fullmatch(r"[a-f0-9]{64}",item["source_sha256"]):return None
        return body
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return None

def conflict_codes(reconciliation,quarterly,*,native_conflict=False):
    """Fixed public review reasons, not a new financial or audit opinion."""
    codes=[]
    if reconciliation.get("qualified") is False:
        if reconciliation.get("status") in ("ISSUER_SOURCE_CONFLICT","PROVIDER_DIFFERENCE_REVIEW"):
            codes.append("QSA_ANNUAL_RECONCILIATION_CONFLICT")
        if (reconciliation.get("audit_opinion") in BAD_AUDIT_OPINIONS
                or any(v in BAD_AUDIT_OPINIONS for v in q.rows(reconciliation.get("observed_audit_opinions")) if isinstance(v,str))):
            codes.append("QSA_AUDIT_OPINION_REVIEW")
    if native_conflict or any(v.get("qualified") is False and v.get("status")=="CONFLICT_REVIEW"
                              for v in q.rows(quarterly) if isinstance(v,dict)):
        codes.append("QSA_QUARTERLY_RECONCILIATION_CONFLICT")
    return codes

def complete(base,reconciliation,report,observations,today,sector,read_multiple):
    """One 100-point conditional review per exact listing/horizon, never a pooled rank."""
    facts=reconciliation.get("issuer_facts",{});out=[];multiples={}
    valid=bool(sector and reconciliation.get("issuer_fact_basis")!="AUDITED_INCOME_ONLY" and reconciliation.get("status") in ("COMPARISON_AVAILABLE","ISSUER_REPORTED_ONLY") and sector.get("annual_source_sha256")==reconciliation.get("issuer_source_sha256") and sector.get("period")==reconciliation.get("period"))
    for venue in base["venue_technical_criteria"]:
        if not venue.get("horizon"):continue
        domains={d["domain"]:d for d in base["domains"]}
        equity=facts.get("TOTAL_EQUITY")
        if valid and sector["sector"]=="NON_FINANCIAL":
            debt=facts.get("BORROWINGS_PLUS_LEASES");cash=facts.get("OPERATING_CASH_FLOW")
            leverage=debt/equity if q.num(debt) and q.num(equity) and equity>0 else None
            solvency=[q._test("REPORTED_TOTAL_EQUITY_POSITIVE",equity,q.num(equity) and equity>0,"RECONCILED_ISSUER_BALANCE"),q._test("DEBT_TO_EQUITY_AT_MOST_ONE",leverage,leverage is not None and leverage<=1,"CONDITIONAL_NON_FINANCIAL_HEURISTIC"),q._test("OPERATING_CASH_POSITIVE",cash,q.num(cash) and cash>0,"AUDITED_FISCAL_CASH_FLOW")]
        elif valid:
            solvency=[q._test(k,item["observed"],item["observed"]<=item["reviewed_threshold"] if item["direction"]=="AT_MOST" else item["observed"]>=item["reviewed_threshold"],"SIGNED_SECTOR_SPECIFIC_THRESHOLD") for k,item in sector["regulatory_criteria"].items()]
        else:solvency=[q._test("CURRENT_SECTOR_AND_ISSUER_REVIEW_REQUIRED",None,False,"NOT_ESTABLISHED")]
        domains["SOLVENCY"]=q._domain("SOLVENCY",25,solvency)
        # Financial businesses cannot be scored on industrial cash conversion.
        if valid and sector["sector"]!="NON_FINANCIAL":
            p=facts.get("OWNERS_PROFIT");parent=facts.get("PARENT_EQUITY")
            roe=p/parent*100 if q.num(p) and q.num(parent) and parent>0 else None
            growth=q.annual(report,"NET_PROFIT").get("change_percent")
            quality=[q._test("PARENT_PROFIT_POSITIVE",p,q.num(p) and p>0,"AUDITED_REPORTED_OWNER_PROFIT"),
                q._test("REPORTED_PROFIT_TO_CLOSING_PARENT_EQUITY_POSITIVE",roe,roe is not None and roe>0,"NOT_AVERAGE_EQUITY_ROE"),
                q._test("REPORTED_PROFIT_GROWTH_POSITIVE",growth if q.num(growth) else None,q.num(growth) and growth>0,"REPORTED_ANNUAL")]
            domains["BUSINESS_QUALITY"]=q._domain("BUSINESS_QUALITY",20,quality)
        if valid and sector["sector"]=="NON_FINANCIAL":
            # Use independently reconciled current issuer facts when provider
            # trend fields are absent. Do not invent prior-year growth or mix
            # parent profit with consolidated net profit.
            profit=facts.get("NET_PROFIT");cash=facts.get("OPERATING_CASH_FLOW")
            conversion=cash/profit if q.num(cash) and q.num(profit) and profit>0 and q.num(cash/profit) else None
            replacements={"NET_PROFIT_POSITIVE":q._test("NET_PROFIT_POSITIVE",profit if q.num(profit) else None,q.num(profit) and profit>0,"RECONCILED_AUDITED_NET_PROFIT"),
                "CASH_AT_LEAST_REPORTED_PROFIT":q._test("CASH_AT_LEAST_REPORTED_PROFIT",conversion,conversion is not None and conversion>=1,"RECONCILED_AUDITED_FISCAL_CASH_CONVERSION")}
            prior=domains["BUSINESS_QUALITY"]["criteria"]
            updated=[replacements.get(x["criterion"],x) if x["status"]=="MISSING" else x for x in prior]
            domains["BUSINESS_QUALITY"]=q._domain("BUSINESS_QUALITY",20,updated)
        if venue["exchange"] not in multiples:multiples[venue["exchange"]]=read_multiple(report.get("isin"),venue["exchange"],today)
        val=multiples[venue["exchange"]]
        # Only the exact as-of dated, reviewed multiple is a valuation criterion.
        comparison=q.obj(val.get("dated_comparison"))
        if (comparison.get("status")=="REVIEWED_DATED_MULTIPLE_COMPARISON" and comparison.get("qualified") is False
                and re.fullmatch(r"[a-f0-9]{64}",comparison.get("evidence_sha256",""))
                and type(comparison.get("historical_observations")) is int and 35<=comparison["historical_observations"]<=120):
            current=comparison.get("current_multiple");median=comparison.get("historical_median_multiple")
            exact=comparison.get("as_of")==venue["as_of"] and q.num(current) and q.num(median) and 0<current and 0<median
        else:
            current=val.get("current_multiple");median=val.get("historical_median_multiple")
            exact=val.get("status")=="CONDITIONAL_MULTIPLE_EXPERIMENT" and val.get("as_of")==venue["as_of"] and q.num(current) and q.num(median) and median>0
        domains["VALUATION"]=q._domain("VALUATION",20,[q._test("REVIEWED_PE_AT_OR_BELOW_OWN_HISTORICAL_MEDIAN",current if exact else None,exact and current<=median,"DATED_MULTIPLE_RELATIVE_TO_OWN_HISTORY_NOT_INTRINSIC_VALUE")])
        domains["TECHNICAL"]=q._domain("TECHNICAL",20,venue["criteria"])
        # Missing sector, reconciliation conflict or audit concern always withholds the total.
        all_domains=list(domains.values())
        complete=(valid and reconciliation.get("audit_opinion") not in BAD_AUDIT_OPINIONS
                  and not base.get("financial_review_conflicts")
                  and not conflict_codes(reconciliation,base.get("quarterly_reconciliation"))
                  and all(d["points"] is not None for d in all_domains))
        out.append({"exchange":venue["exchange"],"instrument_id":venue["id"],"as_of":venue["as_of"],"horizon":venue["horizon"],"sector_type":sector["sector"] if valid else None,"domains":all_domains,"total_score":round(sum(d["points"] for d in all_domains),4) if complete else None,"status":"COMPLETE_CONDITIONAL_SCORE" if complete else "WITHHELD_MISSING_OR_CONFLICTING_INPUT","qualified":False})
    return out
