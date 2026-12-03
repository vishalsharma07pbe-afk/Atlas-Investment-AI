"""Historical business cash sensitivity, explicitly not intrinsic equity valuation.

Operating cash flow is not FCFF/FCFE. A normalized hypothetical distributable
cash amount and user-visible assumed growth/discount rates only illustrate the
effect of assumptions. No fair value, market-price target, or buy/sell gate.
"""
from datetime import date,datetime,timedelta
from collections import Counter
from math import isfinite
import re
from .financial_strength import _block,_values,_recent_common
from .replay_evidence import exact_isin

VERSION="VALUATION-SENSITIVITY-1"
NOTICE=("Historical consolidated provider-reported profit and operating cash, not audited free cash flow. "
        "Hypothetical cash retention, growth, discount and terminal rates are fixed engineering assumptions, "
        "not estimates or sector-specific costs of capital. The discounted amount is a mathematical cash-stream "
        "illustration, not enterprise/equity value or a price target. No margin of safety or recommendation.")
BLOCKERS=("INDEPENDENT_DATED_FORWARD_EARNINGS_REQUIRED","VERIFIED_CAPEX_AND_FREE_CASH_FLOW_REQUIRED",
          "VERIFIED_NET_DEBT_AND_SHARE_BASIS_REQUIRED","DATED_UNADJUSTED_PRICE_REQUIRED",
          "VALIDATED_DISCOUNT_RATE_AND_TERMINAL_ASSUMPTIONS_REQUIRED")
# Keep assumptions separate from historical observations; no fitted growth.
ASSUMPTIONS=(("STRESS",0.30,-5,16,0),("ILLUSTRATIVE",0.50,5,12,3),("OPTIMISTIC",0.70,10,10,4))
REPORTED_VERSION="OFFICIAL-ANNUAL-POST-CAPEX-CASH-1"
REPORTED_NOTICE=("Audited issuer filings anchor aggregate operating cash less gross reported capital purchases. "
                 "Growth and discount assumptions illustrate a five-year cash stream. "
                 "Equity value requires independently reviewed capital, tax, financing and valuation inputs.")

def pv(cash,growth,discount,terminal,years=5):
    if not all(type(x) in (float,int) and isfinite(x) for x in (cash,growth,discount,terminal)) or not 0<cash<=1e12 or not -0.5<=growth<=0.5 or not 0<discount<=0.5 or not 0<=terminal<discount or type(years) is not int or not 1<=years<=10:
        raise ValueError("INVALID_SCENARIO")
    flows=[cash*(1+growth)**i/(1+discount)**i for i in range(1,years+1)]
    terminal_pv=cash*(1+growth)**years*(1+terminal)/(discount-terminal)/(1+discount)**years
    total=sum(flows)+terminal_pv
    if not isfinite(total) or not 0<total<=1e15:raise ValueError("SCENARIO_RANGE")
    return {"explicit_cash_stream_pv_cr":round(sum(flows),4),"terminal_stream_pv_cr":round(terminal_pv,4),
            "hypothetical_cash_stream_pv_cr":round(total,4),"terminal_share_percent":round(100*terminal_pv/total,4)}


def reported_annual(report,instant):
    """Recompute an aggregate cash scenario from the accepted annual filing alone."""
    from . import integrated_valuation as integrated, nse_financial_filings as filings
    from zoneinfo import ZoneInfo
    try:
        today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
        period=date.fromisoformat(report["period"])
        approval=date.fromisoformat(report["board_approval_date"])
        observed=datetime.fromisoformat(report["retrieved_at"])
        if (report["status"]!="REPORTED_ANNUAL_FILING" or report.get("qualified") is not False
                or not filings.annual_document_valid(report,report["isin"],period,report["source_url"],today)
                or not exact_isin(report["isin"]) or not period<=approval<=today
                or observed.tzinfo is None or not instant-timedelta(days=30)<=observed<=instant):return None
        output={"isin":report["isin"],"period":report["period"],"source_url":report["source_url"],
                "source_sha256":report["source_sha256"],"audit_opinion":report.get("audit_opinion"),
                "retrieved_at":report["retrieved_at"],"status":"REPORTED_CASH_RECONCILIATION_REQUIRED",
                "qualified":False,"scenarios":[]}
        if report.get("audit_opinion")!="ISSUER_DECLARED_UNMODIFIED_NOT_SIGNED_REPORT_VERIFIED":
            return {**output,"status":"ANNUAL_AUDIT_EVIDENCE_REVIEW"}
        cash=integrated.reported_cash_inputs(report)
        if cash is None:return output
        sheet=integrated.obj(report.get("annual_balance_sheet"))
        if sheet and (not integrated.amount(sheet.get("cash_equivalents_cr"))
                      or not integrated.near(cash["closing_cash_cr"],sheet["cash_equivalents_cr"])):
            return {**output,"status":"REPORTED_CASH_BASIS_CONFLICT"}
        anchor=round(cash["operating_cash_cr"]-cash["capex_cr"],8)
        output.update(reported_operating_cash_cr=cash["operating_cash_cr"],reported_gross_capex_cr=round(cash["capex_cr"],8),
                      reported_post_capex_cash_cr=anchor,reported_cash_movement_cr=cash["cash_movement_cr"],
                      reported_closing_cash_cr=cash["closing_cash_cr"],cash_sign_basis=cash["cash_sign_basis"])
        if anchor<=0:return {**output,"status":"NONPOSITIVE_REPORTED_POST_CAPEX_CASH"}
        for name,(_,_,growth,discount,terminal) in zip(("BEAR","BASE","BULL"),ASSUMPTIONS):
            flags=pv(anchor,growth/100,discount/100,terminal/100)
            output["scenarios"].append({"case":name,"growth_percent":growth,"discount_percent":discount,
                                        "terminal_growth_percent":terminal,"modeled_years":5,**flags})
        return {**output,"status":"ILLUSTRATIVE_POST_CAPEX_CASH_STREAM"}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,ZeroDivisionError):
        return None


def reported_coverage(reports,instant):
    counts=Counter()
    candidates=[]
    for report in reports:
        observed=reported_annual(report,instant)
        if observed is None:
            counts["INVALID_OR_STALE_ANNUAL_EVIDENCE"]+=1
            continue
        counts[observed["status"]]+=1
        if "reported_post_capex_cash_cr" in observed:candidates.append(observed)
    candidates.sort(key=lambda item:item["isin"])
    candidates.sort(key=lambda item:item["retrieved_at"],reverse=True)
    return {"methodology":REPORTED_VERSION,"status":"REPORTED_CASH_RESEARCH_AVAILABLE" if candidates else "AWAITING_RECONCILED_ANNUAL_CASH",
            "authorized_annual_filings":sum(counts.values()),"status_counts":dict(counts),"items":candidates[:10],
            "qualified":False,"notice":REPORTED_NOTICE}


def summarize(report,instant):
    from zoneinfo import ZoneInfo
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    out={"methodology":VERSION,"status":"AWAITING_MATCHED_HISTORY","historical_periods":[],"scenarios":[],"discount_sensitivity":[],
        "intrinsic_value":None,"margin_of_safety_percent":None,"qualified":False,"blockers":list(BLOCKERS),"notice":NOTICE}
    try:
        stamp=datetime.fromisoformat(report["retrieved_at"])
        if stamp.tzinfo is None or not instant-timedelta(hours=24)<=stamp<=instant or report.get("historical_cache_only") is True:return out
        # Source identity/scope/units checked by the existing financial parser.
        income,inc_source=_block(report,"income_statement");cash,cf_source=_block(report,"cash_flow")
        if not income or not cash:return out
        if any(datetime.fromisoformat(source["retrieved_at"])!=stamp for source in (inc_source,cf_source)):return out
        profits=_values(income,"rows","net_profit",today)
        operating=_values(cash,"rows","operating",today)
        periods=_recent_common([profits,operating],today)
        if len(periods)<4:return out
        periods=periods[-4:]
        out["historical_periods"]=[{"period":p,"reported_net_profit_cr":profits[p],"reported_operating_cash_cr":operating[p]} for p in periods]
        # Show negative cash/profit but never capitalize a negative or mixed
        # four-year operating history; no survivorship-like cherry-picking.
        if any(profits[p]<=0 or operating[p]<=0 for p in periods):
            out["status"]="HISTORICAL_DETERIORATION_REVIEW";return out
        total_profit=sum(profits[p] for p in periods)
        total_cash=sum(operating[p] for p in periods)
        conversion=total_cash/total_profit
        if not isfinite(conversion) or conversion>1e6:
            out["status"]="CASH_CONVERSION_OUTLIER_REVIEW";return out
        out["cash_conversion_ratio"]=round(conversion,4)
        # Lower of latest and four-year mean is a transparent historical anchor,
        # not normalized FCFE. No automatic sector eligibility.
        anchor=min(operating[periods[-1]],total_cash/4)
        out["operating_cash_anchor_cr"]=round(anchor,4)
        out["anchor_rule"]="LOWER_OF_LATEST_AND_FOUR_YEAR_MEAN_OPERATING_CASH"
        for name,retention,growth,discount,terminal in ASSUMPTIONS:
            stream=anchor*retention
            out["scenarios"].append({"case":name,"cash_fraction_percent":100*retention,"annual_growth_percent":growth,
                "discount_percent":discount,"terminal_growth_percent":terminal,"years":5,
                "hypothetical_start_cash_cr":round(stream,4),**pv(stream,growth/100,discount/100,terminal/100)})
        # Isolate the discount-rate and growth assumptions from the cash
        # fraction (50%) and terminal growth (3%). No implied share value.
        for discount in (10,12,14,16):
            out["discount_sensitivity"].append({"discount_percent":discount,"values":[
                {"annual_growth_percent":growth,**pv(anchor*.5,growth/100,discount/100,.03)}
                for growth in (-5,0,5,10)]})
        out["status"]="HYPOTHETICAL_CASH_STREAM_ONLY"
        return out
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,ZeroDivisionError):
        out.update(status="AWAITING_MATCHED_HISTORY",scenarios=[],discount_sensitivity=[]);return out

def fund_coverage(equities,reports,instant):
    """Original weights only. Never aggregate hypothetical present values."""
    seen=set();total=eligible=review=covered=0.
    for h in equities:
        isin,w=h.get("isin"),h.get("weight_percent")
        if not isinstance(isin,str) or not re.fullmatch(r"INE[A-Z0-9]{9}",isin) or isin in seen or type(w) not in (int,float) or not isfinite(w) or not 0<w<=100:
            return {"status":"INVALID_HOLDING_IDENTITIES","notice":NOTICE}
        seen.add(isin);total+=w
        raw=reports.get(isin)
        if not isinstance(raw,dict) or raw.get("isin")!=isin:continue
        assessment=summarize(raw,instant)
        if assessment["status"]=="HYPOTHETICAL_CASH_STREAM_ONLY":eligible+=w;covered+=w
        elif assessment["status"] in ("HISTORICAL_DETERIORATION_REVIEW","CASH_CONVERSION_OUTLIER_REVIEW"):review+=w;covered+=w
    if total>100.5000001:return {"status":"INVALID_HOLDING_IDENTITIES","notice":NOTICE}
    return {"status":"HISTORICAL_CASH_COVERAGE_ONLY" if covered else "AWAITING_EVIDENCE",
        "exact_equity_weight_percent":round(total,4),"assessed_weight_percent":round(covered,4),
        "positive_history_weight_percent":round(eligible,4),"deterioration_review_weight_percent":round(review,4),
        "unassessed_fund_weight_percent":round(max(0,100-covered),4),"intrinsic_valuation_weight_percent":None,
        "notice":"Original reported fund weights with matched historical operating cash/profit observations. No aggregate present value, fund NAV forecast or intrinsic valuation coverage."}
